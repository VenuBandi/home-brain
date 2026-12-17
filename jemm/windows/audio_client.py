"""Home Brain Windows audio endpoint. No cloud speech or automatic retries."""
import argparse
import io
import ipaddress
import json
import os
from pathlib import Path
import subprocess
import sys
import uuid
import wave
from urllib.parse import urlsplit

import httpx

PI_DEFAULT = "http://127.0.0.1:8765"  # Windows SSH local forward to the Pi.
SAMPLE_RATE = 16000
MAX_SECONDS = 15
MAX_WAV_BYTES = SAMPLE_RATE * MAX_SECONDS * 2 + 4096
MAX_RESPONSE_BYTES = 65536
TTS_SCRIPT = (
    "$ErrorActionPreference = 'Stop'; "
    "[Console]::InputEncoding = [System.Text.UTF8Encoding]::new(); "
    "Add-Type -AssemblyName System.Speech; "
    "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
    "try { $s.Volume = 60; $s.SetOutputToDefaultAudioDevice(); "
    "$s.Speak([Console]::In.ReadToEnd()) } finally { $s.Dispose() }"
)


def local_endpoint(value):
    parsed = urlsplit(value)
    try:
        port = parsed.port
    except ValueError as exc:
        raise ValueError("Invalid Pi port") from exc
    if (parsed.scheme not in {"http", "https"} or not parsed.hostname
            or parsed.username or parsed.password or parsed.query or parsed.fragment
            or parsed.path not in {"", "/"} or port == 0):
        raise ValueError("Use an HTTP(S) Pi address without credentials, path or query")
    if parsed.hostname != "localhost":
        try:
            address = ipaddress.ip_address(parsed.hostname)
        except ValueError as exc:
            raise ValueError("Use localhost or an explicit LAN IP for the Pi") from exc
        networks = ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "fc00::/7")
        if not address.is_loopback and not any(address in ipaddress.ip_network(n) for n in networks
                                               if address.version == ipaddress.ip_network(n).version):
            raise ValueError("Pi endpoint must stay on loopback or a private LAN")
    return value.rstrip("/")


def validate_wav(data):
    if not data or len(data) > MAX_WAV_BYTES:
        raise ValueError("Audio must be a WAV of at most 15 seconds")
    try:
        with wave.open(io.BytesIO(data), "rb") as wav:
            frames = wav.getnframes()
            if (wav.getnchannels(), wav.getsampwidth(), wav.getframerate(), wav.getcomptype()) != (1, 2, SAMPLE_RATE, "NONE"):
                raise ValueError("Input must be mono PCM16 WAV at 16000 Hz")
            if not 1 <= frames <= SAMPLE_RATE * MAX_SECONDS:
                raise ValueError("Audio must contain between 1 frame and 15 seconds")
            if len(wav.readframes(frames + 1)) != frames * 2:
                raise ValueError("Truncated WAV audio")
    except (wave.Error, EOFError) as exc:
        raise ValueError("Invalid WAV audio") from exc
    return data


def record(seconds=5.0, rate=SAMPLE_RATE, device=None):
    if rate != SAMPLE_RATE or not 0.5 <= seconds <= MAX_SECONDS:
        raise ValueError("Record 0.5 to 15 seconds at 16000 Hz")
    import sounddevice as sd
    count = int(seconds * rate)
    chunks = []
    print(f"[capture] Speak now; recording {seconds:g} seconds.", flush=True)
    with sd.RawInputStream(samplerate=rate, channels=1, dtype="int16", device=device) as stream:
        while count:
            size = min(count, 1600)
            data, overflow = stream.read(size)
            if overflow:
                raise RuntimeError("Microphone buffer overflow; recording discarded")
            chunks.append(bytes(data))
            count -= size
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wav:
        wav.setparams((1, 2, rate, 0, "NONE", "not compressed"))
        wav.writeframes(b"".join(chunks))
    return validate_wav(buf.getvalue())


def play_recording(data, device=None):
    validate_wav(data)
    import sounddevice as sd
    with wave.open(io.BytesIO(data), "rb") as wav:
        pcm = wav.readframes(wav.getnframes())
    with sd.RawOutputStream(samplerate=SAMPLE_RATE, channels=1, dtype="int16", device=device) as stream:
        if stream.write(pcm):
            raise RuntimeError("Playback buffer underflow; audible playback not verified")


def request_json(client, method, path, **kwargs):
    with client.stream(method, path, **kwargs) as response:
        response.raise_for_status()
        data = bytearray()
        for chunk in response.iter_bytes(chunk_size=4096):
            data.extend(chunk)
            if len(data) > MAX_RESPONSE_BYTES:
                raise ValueError("Pi response exceeds 64 KiB")
    try:
        result = json.loads(data)
    except (ValueError, UnicodeError) as exc:
        raise ValueError("Pi returned invalid JSON") from exc
    if not isinstance(result, dict):
        raise ValueError("Pi response must be an object")
    return result


def send_audio(client, data, request_id):
    validate_wav(data)
    return request_json(client, "POST", "/transcribe", headers={"X-Request-ID": request_id},
                        files={"file": ("audio.wav", data, "audio/wav")})


def send_text(client, text, request_id):
    if not 1 <= len(text.strip()) <= 1000:
        raise ValueError("Text command must contain 1 to 1000 characters")
    return request_json(client, "POST", "/command", headers={"X-Request-ID": request_id}, json={"text": text})


def spoken_reply(result):
    transcript, reply = result.get("transcript"), result.get("response")
    if not isinstance(transcript, str) or not transcript.strip() or len(transcript) > 4000:
        raise ValueError("Pi did not return a valid transcript")
    # Compatibility guard for the first scaffold: an ASR diagnostic is not speech.
    if transcript.lower().startswith(("[whisper not installed", "[transcription error:")):
        raise ValueError("Pi ASR is unavailable or failed; no speech transcription was verified")
    if result.get("status") in {"failed", "error", "unavailable", "unconfirmed", "partial", "interrupted"}:
        raise ValueError("Pi did not confirm successful processing; inspect its result before retrying")
    if not isinstance(reply, str) or not reply.strip() or len(reply) > 4000:
        raise ValueError("Pi did not return valid response text")
    action = result.get("action")
    simulated = result.get("source") == "simulated"
    if action is not None:
        if not isinstance(action, dict):
            raise ValueError("Pi returned an invalid action")
        simulated = simulated or action.get("status") == "simulated"
        if not simulated:
            raise ValueError("This client demo requires simulated actions to be labeled")
    if simulated and not reply.lower().startswith("simulation."):
        reply = "Simulation. " + reply
    return reply


def speak(text):
    if sys.platform != "win32":
        raise RuntimeError("Windows local TTS requires Windows; use --no-speak for software checks")
    if not isinstance(text, str) or not 1 <= len(text) <= 4000:
        raise ValueError("Invalid speech text")
    # Response is input data, never interpolated into PowerShell executable code.
    subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", TTS_SCRIPT],
                   input=text.encode("utf-8"), capture_output=True, check=True, timeout=60)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pi", default=PI_DEFAULT, help="Loopback SSH forward or explicit private Pi IP")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--text", help="Explicit text test; does not test microphone or ASR")
    modes.add_argument("--input-wav", type=Path, help="Existing mono PCM16 16 kHz WAV, at most 15 seconds")
    modes.add_argument("--audio-test", action="store_true", help="Record and replay locally; no Pi requests")
    modes.add_argument("--tts-test", action="store_true", help="Test installed Windows voice locally; no Pi requests")
    modes.add_argument("--devices", action="store_true", help="List local recording/playback devices; no Pi requests")
    parser.add_argument("--duration", type=float, default=5.0)
    parser.add_argument("--input-device", type=int)
    parser.add_argument("--output-device", type=int, help="Device for recorded-audio replay; Windows TTS uses OS default")
    parser.add_argument("--request-id", default=None, help="Reuse only for retrying the exact same input after inspecting state")
    parser.add_argument("--no-speak", action="store_true", help="Text output only; no playback verification")
    args = parser.parse_args(argv)
    if not 0.5 <= args.duration <= MAX_SECONDS:
        parser.error("--duration must be 0.5 to 15 seconds")
    request_id = args.request_id or str(uuid.uuid4())
    if not 1 <= len(request_id) <= 100 or any(not (c.isascii() and (c.isalnum() or c in "._:-")) for c in request_id):
        parser.error("--request-id must contain 1 to 100 ASCII letters, digits or ._:-")
    try:
        if args.devices:
            import sounddevice as sd
            print(sd.query_devices())
            return 0
        if args.tts_test:
            speak("Home Brain local Windows speech test.")
            print("[playback] TTS call completed. Please confirm whether you heard it.")
            return 0
        if args.audio_test:
            input("Press Enter to record, then speak. ")
            data = record(args.duration, device=args.input_device)
            print("[playback] Replaying your recording locally.")
            play_recording(data, args.output_device)
            print("[hardware] Recording and playback calls completed; audible result needs your confirmation.")
            return 0
        address = local_endpoint(args.pi)
        token = os.getenv("HOME_BRAIN_VOICE_TOKEN", "")
        if "\r" in token or "\n" in token:
            raise ValueError("Invalid voice token")
        headers = {"Authorization": "Bearer " + token} if token else {}
        with httpx.Client(base_url=address, headers=headers, trust_env=False,
                          follow_redirects=False, timeout=httpx.Timeout(120, connect=5)) as client:
            health = request_json(client, "GET", "/ping", timeout=5)
            if health.get("status") != "alive" or health.get("service") != "jemm-voice-server":
                raise ValueError("Address is not a healthy Home Brain Pi voice server")
            print(f"[request-id] {request_id} (no automatic retries)")
            if args.text is not None:
                print("[mode] TEXT TEST: microphone and ASR are bypassed.")
                result = send_text(client, args.text, request_id)
            else:
                if args.input_wav:
                    with args.input_wav.open("rb") as source:
                        data = validate_wav(source.read(MAX_WAV_BYTES + 1))
                    print("[mode] FILE TEST: microphone is bypassed.")
                else:
                    input("Press Enter to record your command. ")
                    data = record(args.duration, device=args.input_device)
                result = send_audio(client, data, request_id)
        if "request_id" in result and result["request_id"] != request_id:
            raise ValueError("Pi returned a different request ID")
        reply = spoken_reply(result)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        print(f"[reply] {reply}")
        if args.no_speak:
            print("[playback] Skipped (--no-speak); no spoken result verified.")
        else:
            speak(reply)
            print("[playback] Windows local TTS call completed; audible result needs your confirmation.")
        return 0
    except KeyboardInterrupt:
        print("\n[stopped] If upload started, inspect Pi state before retrying.", file=sys.stderr)
        return 130
    except httpx.HTTPStatusError as exc:
        print(f"[failed] Pi returned HTTP {exc.response.status_code}; no automatic retry.", file=sys.stderr)
    except httpx.TimeoutException:
        print("[failed] Pi request timed out. Outcome may be unknown; inspect state before retrying.", file=sys.stderr)
    except (ImportError, OSError, ValueError, RuntimeError, httpx.HTTPError, subprocess.SubprocessError, EOFError) as exc:
        print(f"[failed] {exc}. No hardware success claimed.", file=sys.stderr)
    except Exception as exc:
        # PortAudio errors use their own exception type. Never silently switch to typed commands.
        print(f"[failed] {type(exc).__name__}: audio/request did not complete. No automatic text fallback.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
