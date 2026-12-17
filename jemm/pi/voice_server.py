"""
Jemm Pi Voice Server
Receives audio from Windows client, transcribes with Whisper, returns response.
Run on Pi: python3 voice_server.py
"""
import io
import json
import os
import subprocess
import tempfile
import time
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import JSONResponse
import uvicorn

app = FastAPI(title="Jemm Voice Server")

# Simple rule-based responder — no cloud, no LLM key needed
COMMANDS = {
    "light on":        ("turn_on",  "living_room", "light", "Turning on the living room light."),
    "light off":       ("turn_off", "living_room", "light", "Turning off the living room light."),
    "lights on":       ("turn_on",  "living_room", "light", "Turning on the lights."),
    "lights off":      ("turn_off", "living_room", "light", "Turning off the lights."),
    "turn on the light":  ("turn_on",  "living_room", "light", "Turning on the light."),
    "turn off the light": ("turn_off", "living_room", "light", "Turning off the light."),
    "what time is it": (None, None, None, None),  # handled inline
    "hello":           (None, None, None, "Hello! I am Jemm. How can I help?"),
    "hi":              (None, None, None, "Hi there! I am Jemm."),
    "stop":            (None, None, None, "Stopping."),
}

# Simulated device state
_state: dict = {}


def transcribe(audio_bytes: bytes, fmt: str = "wav") -> str:
    """Transcribe audio using local whisper if available, else return placeholder."""
    try:
        import whisper
        with tempfile.NamedTemporaryFile(suffix=f".{fmt}", delete=False) as f:
            f.write(audio_bytes)
            tmp = f.name
        model = whisper.load_model("tiny")
        result = model.transcribe(tmp, fp16=False)
        os.unlink(tmp)
        return result["text"].strip().lower()
    except ImportError:
        return "[whisper not installed — text mode only]"
    except Exception as e:
        return f"[transcription error: {e}]"


def respond(text: str) -> dict:
    text_lower = text.lower().strip(" .,!?")

    # Time query
    if "time" in text_lower:
        t = time.strftime("%I:%M %p")
        return {"transcript": text, "intent": "time_query", "response": f"It is {t}.", "action": None}

    # Match commands
    for phrase, (action, room, device, reply) in COMMANDS.items():
        if phrase in text_lower:
            if action:
                key = f"{room}/{device}"
                _state[key] = action
                status = "simulated"
                return {
                    "transcript": text,
                    "intent": phrase,
                    "response": reply,
                    "action": {"type": action, "room": room, "device": device, "status": status},
                }
            elif reply:
                return {"transcript": text, "intent": phrase, "response": reply, "action": None}

    return {
        "transcript": text,
        "intent": "unknown",
        "response": f"I heard: {text}. I do not know that command yet.",
        "action": None,
    }


@app.get("/ping")
def ping():
    return {"status": "alive", "service": "jemm-voice-server", "ts": time.time()}


@app.post("/transcribe")
async def transcribe_audio(file: UploadFile = File(...)):
    """Receive audio file, transcribe, return JSON with transcript + response."""
    if file.size and file.size > 5 * 1024 * 1024:
        raise HTTPException(400, "Audio too large (max 5MB)")
    audio = await file.read()
    fmt = Path(file.filename or "audio.wav").suffix.lstrip(".") or "wav"
    transcript = transcribe(audio, fmt)
    result = respond(transcript)
    return JSONResponse(result)


@app.post("/command")
async def text_command(body: dict):
    """Accept plain text command (for testing without audio)."""
    text = body.get("text", "").strip()
    if not text:
        raise HTTPException(400, "text required")
    return JSONResponse(respond(text))


@app.get("/state")
def get_state():
    return JSONResponse({"devices": _state, "ts": time.time()})


if __name__ == "__main__":
    port = int(os.getenv("PORT", "8765"))
    print(f"[jemm] voice server starting on 0.0.0.0:{port}")
    uvicorn.run(app, host="0.0.0.0", port=port, log_level="info")
