"""
Jemm Pi Voice Server — Phase 2
Receives audio or text, routes through validated speaker runtime.
Run from repo root: python -m jemm.pi.voice_server

Binds to loopback by default; set JEMM_BIND=0.0.0.0 only on a network
where you have added authentication (HOME_BRAIN_VOICE_TOKEN).
"""
import asyncio
import hashlib
import io
import logging
import os
import sys
import tempfile
import time
import wave
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import JSONResponse
import uvicorn

# Speaker runtime imports — the server must run from the home-brain repo root.
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from speaker.runtime import SpeakerEngine
from speaker.schema import load_settings

log = logging.getLogger("jemm.voice")

# ---------------------------------------------------------------------------
# General chat via Ollama (fallback for non-home-control input)
# ---------------------------------------------------------------------------
OLLAMA_URL = os.getenv("OLLAMA_URL", "http://127.0.0.1:11434")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "nemotron-mini")

async def _chat_fallback(text: str) -> str:
    """Call Ollama for general questions. Returns reply text."""
    import httpx
    payload = {
        "model": OLLAMA_MODEL,
        "stream": False,
        "messages": [
            {"role": "system", "content": "You are Jemm, a helpful home assistant. Be concise."},
            {"role": "user", "content": text},
        ],
    }
    async with httpx.AsyncClient(timeout=30, trust_env=False) as client:
        r = await client.post(f"{OLLAMA_URL}/api/chat", json=payload)
        r.raise_for_status()
        return r.json()["message"]["content"].strip()


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
SAMPLE_RATE = 16000
MAX_SECONDS = 15
MAX_WAV_BYTES = SAMPLE_RATE * MAX_SECONDS * 2 + 4096  # 15 s PCM16 + header
MAX_REQUEST_ID_LEN = 100

# One inference at a time — Pi Zero 2 W has 512 MB RAM.
_inference_lock = asyncio.Lock()

# ---------------------------------------------------------------------------
# ASR — check at startup, do not download models on the first request.
# ---------------------------------------------------------------------------
_asr_available: bool = False


def _check_asr() -> bool:
    try:
        import whisper  # noqa: F401
        # Verify a model is already cached; never trigger a download here.
        cache = Path(os.path.expanduser("~/.cache/whisper"))
        return any(cache.glob("tiny*.pt")) if cache.exists() else False
    except ImportError:
        return False


# ---------------------------------------------------------------------------
# Audio validation (server-side mirror of client validation)
# ---------------------------------------------------------------------------
def _validate_wav(data: bytes) -> None:
    if not data or len(data) > MAX_WAV_BYTES:
        raise ValueError(f"Audio must be a WAV of at most {MAX_SECONDS} seconds")
    try:
        with wave.open(io.BytesIO(data), "rb") as wav:
            frames = wav.getnframes()
            params = (wav.getnchannels(), wav.getsampwidth(), wav.getframerate(), wav.getcomptype())
            if params != (1, 2, SAMPLE_RATE, "NONE"):
                raise ValueError("Input must be mono PCM16 WAV at 16000 Hz")
            if not 1 <= frames <= SAMPLE_RATE * MAX_SECONDS:
                raise ValueError("Audio must contain between 1 frame and 15 seconds")
            # Read all frames to detect truncated files.
            if len(wav.readframes(frames + 1)) != frames * 2:
                raise ValueError("Truncated WAV audio")
    except (wave.Error, EOFError) as exc:
        raise ValueError("Invalid WAV audio") from exc


# ---------------------------------------------------------------------------
# Transcription — returns text or raises; never returns a diagnostic string.
# ---------------------------------------------------------------------------
async def _transcribe(audio_bytes: bytes) -> str:
    if not _asr_available:
        raise RuntimeError("ASR unavailable: whisper is not installed or no model is cached on this device")
    tmp_path: str | None = None
    async with _inference_lock:
        try:
            import whisper
            with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
                f.write(audio_bytes)
                tmp_path = f.name
            loop = asyncio.get_running_loop()
            # Run blocking inference in a thread so the event loop stays alive.
            model = await loop.run_in_executor(None, whisper.load_model, "tiny")
            result = await loop.run_in_executor(None, lambda: model.transcribe(tmp_path, fp16=False))
            text = result["text"].strip()
            if not text:
                raise ValueError("ASR returned an empty transcript")
            return text
        finally:
            if tmp_path:
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass


# ---------------------------------------------------------------------------
# Auth helper
# ---------------------------------------------------------------------------
def _check_token(request: Request) -> None:
    expected = os.getenv("HOME_BRAIN_VOICE_TOKEN", "")
    if not expected:
        return
    auth = request.headers.get("Authorization", "")
    if not auth.startswith("Bearer ") or auth[7:] != expected:
        raise HTTPException(401, "Invalid or missing voice token")


# ---------------------------------------------------------------------------
# Response builder — maps SpeakerEngine result to client contract
# ---------------------------------------------------------------------------
def _build_response(engine_result: dict, transcript: str, request_id: str) -> dict:
    action = None
    steps = engine_result.get("steps", [])
    if steps:
        step = steps[0]
        action = {
            "type": step.get("operation"),
            "target": step.get("target"),
            "confirmed": step.get("confirmed", False),
            "status": "simulated" if engine_result.get("source") == "simulated" else step.get("state", {}).get("state", "unknown"),
        }
    return {
        "request_id": request_id,
        "transcript": transcript,
        "response": engine_result.get("reply", ""),
        "source": engine_result.get("source", "simulated"),
        "status": engine_result.get("status", "failed"),
        "action": action,
        "replayed": engine_result.get("replayed", False),
    }


# ---------------------------------------------------------------------------
# Validate and normalise the X-Request-ID header
# ---------------------------------------------------------------------------
def _request_id(request: Request, override: str | None = None) -> str:
    rid = override or request.headers.get("X-Request-ID") or ""
    rid = rid.strip()
    if not rid:
        import uuid
        return str(uuid.uuid4())
    if not 1 <= len(rid) <= MAX_REQUEST_ID_LEN:
        raise HTTPException(400, "X-Request-ID must be 1 to 100 characters")
    if any(not (c.isascii() and (c.isalnum() or c in "._:-")) for c in rid):
        raise HTTPException(400, "X-Request-ID contains disallowed characters")
    return rid


# ---------------------------------------------------------------------------
# App and engine
# ---------------------------------------------------------------------------
app = FastAPI(title="Jemm Voice Server", docs_url=None, redoc_url=None)
_engine: SpeakerEngine | None = None


@app.on_event("startup")
async def _startup() -> None:
    global _engine, _asr_available
    _asr_available = _check_asr()
    config_path = os.getenv("JEMM_CONFIG", str(Path(__file__).parents[2] / "speaker" / "config.example.json"))
    settings = load_settings(config_path)
    _engine = SpeakerEngine(settings)
    log.info("voice server ready | asr=%s config=%s", _asr_available, config_path)


@app.on_event("shutdown")
async def _shutdown() -> None:
    if _engine:
        await _engine.close()


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------
@app.get("/ping")
def ping() -> dict:
    return {"status": "alive", "service": "jemm-voice-server", "asr": _asr_available, "ts": time.time()}


@app.post("/transcribe")
async def transcribe_audio(request: Request, file: UploadFile = File(...)) -> JSONResponse:
    _check_token(request)
    if not _asr_available:
        raise HTTPException(503, "ASR unavailable: whisper is not installed or no model cached on this device")
    # Bound the upload read to avoid memory exhaustion.
    audio = await file.read(MAX_WAV_BYTES + 1)
    try:
        _validate_wav(audio)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    try:
        transcript = await _transcribe(audio)
    except RuntimeError as exc:
        raise HTTPException(503, str(exc))
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    rid = _request_id(request)
    try:
        result = await _engine.handle(transcript, rid)
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    return JSONResponse(_build_response(result, transcript, rid))


@app.post("/command")
async def text_command(request: Request, body: dict) -> JSONResponse:
    _check_token(request)
    text = (body.get("text") or "").strip()
    if not 1 <= len(text) <= 1000:
        raise HTTPException(400, "text must be 1 to 1000 characters")
    rid = _request_id(request)
    try:
        result = await _engine.handle(text, rid)
        # Unknown/failed commands fall through to general chat
        if result.get("status") in ("failed",) and result.get("intent") != "unknown":
            raise ValueError("unrecognised")
    except ValueError:
        # Not a home command — route to general chat
        try:
            reply = await _chat_fallback(text)
        except Exception as exc:
            log.warning("ollama fallback failed: %s", exc)
            raise HTTPException(503, "General chat unavailable; check Ollama is running")
        return JSONResponse({
            "request_id": rid,
            "transcript": text,
            "response": reply,
            "source": "llm",
            "status": "completed",
            "action": None,
            "replayed": False,
        })
    return JSONResponse(_build_response(result, text, rid))


@app.get("/state")
async def get_state(request: Request) -> JSONResponse:
    _check_token(request)
    targets = list(_engine.config.devices.keys())
    states = {t: _engine.store.get_state(t) for t in targets}
    return JSONResponse({"devices": states, "ts": time.time()})


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
    host = os.getenv("JEMM_BIND", "127.0.0.1")
    port = int(os.getenv("PORT", "8765"))
    if host not in ("127.0.0.1", "::1", "localhost"):
        token = os.getenv("HOME_BRAIN_VOICE_TOKEN", "")
        if not token:
            print("[jemm] ERROR: Set HOME_BRAIN_VOICE_TOKEN before binding to a non-loopback address.", file=sys.stderr)
            sys.exit(1)
    print(f"[jemm] voice server starting on {host}:{port} | asr_check={_check_asr()}")
    uvicorn.run(app, host=host, port=port, log_level="info")
