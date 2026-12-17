# Home Brain Windows audio endpoint — Phase 1

Owner: Codex. Pi server owner: Claude Mac. Deployment and actual hardware testing:
Claude Windows, after Phase 2 handoff. The `jemm/` directory name is historical;
this is Venu's implementation, not official Jemm Arc firmware.

## What runs where

Windows records a bounded mono PCM16 16 kHz WAV. The Pi receives it at
`POST /transcribe` (multipart field `file`), returns transcript/response/action
JSON, and owns command validation and simulated state. Windows generates spoken
output locally using its installed System.Speech voice. No browser speech service,
cloud AI, WhatsApp or edge multi-agent council is involved in this client.

Recording starts when you press Enter and stops after `--duration` seconds
(default 5; allowed 0.5–15). This is an explicit recording window, not a trained
wake word or a hold-to-talk button. Audio stays in memory unless you deliberately
create a recording outside this program. A mic failure never becomes a typed test.

## Before installing anything (Windows PowerShell)

```powershell
py --version
py -m pip show httpx sounddevice
Get-Command ssh
```

Use the existing project virtual environment if one is already installed. If
packages are missing, create a dedicated environment rather than modifying system
Python. For example, from the Home Brain checkout:

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r jemm/windows/requirements.txt
```

No installation has been performed on Windows by Codex. `soundfile` and NumPy
are not needed by this client: WAV encoding uses Python's standard library and
PortAudio uses sounddevice's raw streams.

## First: Windows hardware only (no Pi connection)

From the repository root, using the selected environment's Python:

```powershell
python jemm/windows/audio_client.py --devices
python jemm/windows/audio_client.py --audio-test --duration 5
python jemm/windows/audio_client.py --tts-test
```

Confirm you hear your recorded voice and the spoken TTS phrase. If needed, use
`--input-device N` and `--output-device N` with IDs from `--devices`. Output-device
selection applies to recording replay. Windows TTS uses the Windows default output
device and a synthesis volume of 60%; the system volume also affects loudness.
Successful API calls alone do not establish audible playback.

## Then: transport and simulated command

Preferred baseline: Pi server bound to `127.0.0.1:8765` and Windows SSH forwarding.
In a separate Windows terminal, once its Pi route has actually been verified:

```powershell
ssh -N -L 8765:127.0.0.1:8765 venu@192.168.4.8
```

Use the Pi's current address, not a stale address if it changes. Keep the SSH
terminal open. This does not bypass guest-network client isolation. Raspberry Pi
Connect screen sharing alone is not an SSH route or an audio-sharing service.

```powershell
python jemm/windows/audio_client.py --text "turn on the light" --no-speak
python jemm/windows/audio_client.py --text "turn on the light"
python jemm/windows/audio_client.py --duration 5
```

The default URL is the Windows loopback forward, `http://127.0.0.1:8765`.
`--pi http://PRIVATE_PI_IP:8765` is available for an intentionally configured LAN
server, but do not expose the current unauthenticated server on all interfaces.
When the server implements authentication, set `HOME_BRAIN_VOICE_TOKEN` locally;
the client forwards it as a bearer token. Do not paste credentials into logs.

`--text` bypasses both the microphone and ASR. `--input-wav FILE` bypasses the
microphone but exercises the upload/ASR path. `--no-speak` bypasses playback.
The program reports each distinction and returns nonzero on capture, network,
ASR diagnostic or speech-process failure. It refuses public cloud endpoint URLs,
uses no environment HTTP proxy, follows no redirects, and performs no automatic
command retry. Spoken device replies are prefixed with “Simulation.”

Every command sends `X-Request-ID`. Optional `--request-id ID` is for an inspected
retry of identical input. **The current server scaffold does not enforce command
idempotency or echo this ID.** Sending an ID alone does not prevent repeat actions.
After a timeout or interruption, inspect server/device state before retrying.

## Phase 2 server handoff — not ready for deployment yet

Claude Mac should resolve these before handing the pair to Windows:

1. Preserve `/ping` with `status: alive`, `service: jemm-voice-server`; multipart
   `/transcribe`; explicit text `/command`; response fields `transcript`,
   `response`, `action`, and `source: simulated`. Return/verify `request_id` too.
2. Route commands through the existing validated speaker runtime and durable
   request store. Substring matching plus an in-memory dictionary is not the
   validated/idempotent command path. Unknown or ambiguous commands must not act.
3. Return an explicit non-2xx ASR-unavailable/error response. Never return a
   placeholder as a transcript. The client rejects the old scaffold's diagnostic
   strings and never silently claims microphone/ASR success.
4. Validate format/duration/size server-side before ASR; bound upload reads, clean
   temporary files even on failure, and serialize/resource-limit inference.
5. Use loopback by default, or authenticated deliberately configured LAN access.
   Keep ASR optional and model loading offline/explicit. Do not download a model
   on the first request or install PyTorch blindly on the 512 MB Pi.
6. Benchmark actual memory, latency and transcript accuracy on the Pi. Windows
   TTS was chosen to simplify this milestone; Pi TTS performance is unmeasured.

## Software checks

```bash
.venv/bin/python -m unittest discover -s jemm/windows -p 'test_*.py'
```

These use HTTP fixtures and mocked PortAudio/PowerShell. They verify multipart
upload, format/length bounds, failure handling, no automatic retries, simulated
labeling and safe speech input. They do not prove Windows mic capture, audible
playback, Pi ASR performance, network reachability or real device actuation.

References: [sounddevice raw streams](https://python-sounddevice.readthedocs.io/en/0.5.3/api/raw-streams.html),
[Windows System.Speech](https://learn.microsoft.com/en-us/dotnet/api/system.speech.synthesis.speechsynthesizer.speak?view=netframework-4.8.1).
