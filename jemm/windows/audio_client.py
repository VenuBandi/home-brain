"""
Jemm Windows Audio Client
Records mic, sends to Pi voice server, prints response.
Run on Windows: python audio_client.py --pi http://PI_IP:8765

Dependencies: pip install sounddevice soundfile httpx
"""
import argparse
import io
import sys
import time

PI_DEFAULT = "http://192.168.4.8:8765"
SAMPLE_RATE = 16000
CHANNELS = 1
DURATION = 5  # seconds to record


def record(seconds: int, rate: int) -> bytes:
    try:
        import sounddevice as sd
        import soundfile as sf
        print(f"[jemm] Recording {seconds}s... speak now")
        audio = sd.rec(int(seconds * rate), samplerate=rate, channels=CHANNELS, dtype="int16")
        sd.wait()
        buf = io.BytesIO()
        sf.write(buf, audio, rate, format="WAV", subtype="PCM_16")
        return buf.getvalue()
    except ImportError:
        print("[jemm] sounddevice/soundfile not installed. Using text mode.")
        return b""


def send_audio(pi_url: str, audio_bytes: bytes) -> dict:
    import httpx
    files = {"file": ("audio.wav", audio_bytes, "audio/wav")}
    r = httpx.post(f"{pi_url}/transcribe", files=files, timeout=30)
    r.raise_for_status()
    return r.json()


def send_text(pi_url: str, text: str) -> dict:
    import httpx
    r = httpx.post(f"{pi_url}/command", json={"text": text}, timeout=10)
    r.raise_for_status()
    return r.json()


def speak(text: str):
    """Text to speech on Windows using built-in TTS."""
    try:
        import subprocess
        subprocess.run(
            ["powershell", "-Command",
             f'Add-Type -AssemblyName System.Speech; '
             f'$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; '
             f'$s.Speak("{text}")'],
            check=True, capture_output=True,
        )
    except Exception:
        print(f"[jemm] (TTS unavailable) Response: {text}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--pi", default=PI_DEFAULT)
    parser.add_argument("--text", help="Skip mic, send text command directly")
    parser.add_argument("--duration", type=int, default=DURATION)
    args = parser.parse_args()

    # Test connection
    try:
        import httpx
        r = httpx.get(f"{args.pi}/ping", timeout=5)
        print(f"[jemm] Pi connected: {r.json().get('status')}")
    except Exception as e:
        print(f"[jemm] Cannot reach Pi at {args.pi}: {e}")
        sys.exit(1)

    if args.text:
        result = send_text(args.pi, args.text)
    else:
        audio = record(args.duration, SAMPLE_RATE)
        if not audio:
            # fallback to text mode
            text = input("[jemm] Type command: ")
            result = send_text(args.pi, text)
        else:
            result = send_audio(args.pi, audio)

    print(f"\n[transcript] {result.get('transcript', '')}")
    print(f"[intent]     {result.get('intent', '')}")
    print(f"[response]   {result.get('response', '')}")
    if result.get("action"):
        print(f"[action]     {result['action']}")

    speak(result.get("response", ""))


if __name__ == "__main__":
    main()
