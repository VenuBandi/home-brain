# Jemm — Voice Assistant Demo

Windows mic → Pi brain → Windows speakers

## Architecture

```
[Windows mic] → audio_client.py → POST /transcribe
                                        ↓
                               [Pi voice_server.py]
                                        ↓
                               Whisper tiny (STT)
                                        ↓
                               Rule-based responder
                                        ↓
                               JSON response
                                        ↓
                [Windows] ← response text ← TTS (Windows built-in)
```

## Pi Setup (run on Pi)

```bash
cd ~/home-brain/jemm/pi
pip3 install --break-system-packages -r requirements.txt
python3 voice_server.py
```

Server starts at `http://0.0.0.0:8765`

## Windows Setup (run on Windows)

```bash
cd jemm/windows
pip install -r requirements.txt

# Text mode (no mic needed for testing)
python audio_client.py --pi http://192.168.4.8:8765 --text "turn on the light"

# Voice mode (uses mic)
python audio_client.py --pi http://192.168.4.8:8765
```

## Supported Commands

| Say | Action |
|---|---|
| "light on" / "lights on" | Simulates light on |
| "light off" / "lights off" | Simulates light off |
| "what time is it" | Returns current time |
| "hello" / "hi" | Greeting |

## Notes

- Whisper tiny model (~150MB) downloads on first run
- Without Whisper installed, server accepts text commands only via `/command`
- No cloud calls, no API keys required
- Windows TTS uses built-in PowerShell speech synthesis
