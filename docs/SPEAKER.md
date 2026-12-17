# Home Brain local speaker prototype

This adds a deployable **software prototype** for the computer inside a smart
speaker, or a home hub connected to a microphone and speaker. It is Home Brain
code, not Jemm Arc firmware. The exact board, microphone drivers, acoustic
performance, and enclosure remain hardware choices.

## What the public products establish

| Reference | Publicly documented behavior | Design used here |
| --- | --- | --- |
| [Jemm Arc](https://jemm.ai/jemm-arc) and [privacy policy](https://jemm.ai/privacy) | Local NVIDIA hardware; local NLP, video analysis and automation for local features; some hosted features are optional | Local speech/control endpoints and optional local inference |
| [Jemm IoT role](https://jemm.ai/careers/iot-engineer) | Device firmware, embedded Linux, hardware bring-up and home-device integration | A Linux application/service boundary; board firmware remains separate |
| [Jemm AI role](https://jemm.ai/careers/ai-engineer) | Agent orchestration, memory, device integration, Redis and other stores | Existing eight council roles plus an execution/state layer |
| [Amazon Echo / Alexa Skills Kit](https://developer.amazon.com/en-US/docs/alexa/ask-overviews/what-is-the-alexa-skills-kit.html) | Activation followed by cloud recognition and skill invocation | Clear separation between activation, understanding and actions |
| [Google Nest privacy](https://support.google.com/googlenest/answer/9415830) | Standby until activation; activated requests can go to Google servers | Explicit microphone activation and listening lifecycle |
| [HomePod privacy](https://support.apple.com/guide/homepod/apd99ee29027/homepod) | Siri activation and visible listening/thinking/responding states | Capture, process and playback as separate states |
| [Home Assistant Assist](https://contributors.home-assistant.io/core/internals/assist-pipelines/) | A voice satellite captures audio and plays responses; the pipeline handles recognition, intents and speech | The closest open implementation reference for a local prototype |

These sources establish product behavior, not access to proprietary source code.
No public Jemm Arc installation SDK or board-specific firmware was verified in
the pages reviewed. An actual Arc integration needs Jemm's engineering interface.

## Architecture

```mermaid
flowchart TD
    Mic["Microphone activation"] --> ASR["Local Whisper speech recognition"]
    ASR --> Router["Intent router"]
    Router -->|"Known command"| Executor["Validated device actions"]
    Router -->|"Other phrasing, optional"| Planner["Local model proposes a plan"]
    Planner --> Review["Human reviews and issues an exact command"]
    Review --> Executor
    Executor --> HA["Home Assistant local device adapter"]
    HA --> Feedback["Read reported device state"]
    Feedback --> TTS["Local Piper response"]
    HA --> Sensors["Physical sensor relay to Redis"]
    Sensors --> Council["Eight Home Brain roles"]
    Council -->|"Recommendations only"| TTS
```

Routine commands bypass the council's collection window. Sensor incidents use the
existing council. Roles can share locally installed model weights; they do not
require eight large models resident at once. Actual inference capacity and
response time must be measured on the selected device.

## Implemented behavior and limits

| Component | This implementation |
| --- | --- |
| Intent handling | Named lights/fans on/off; light brightness; Celsius thermostat setpoints; status; three example scenes |
| Optional local LLM | A validated proposal only. It never directly actuates a device; issue an exact supported command after review |
| Real control | Home Assistant REST calls followed by state readback; partial and unconfirmed results are reported explicitly |
| Demo control | SQLite-backed software state, clearly labeled `mode: demo`, `source: simulated` and spoken as “Simulation” |
| Speech recognition | Actual Whisper server multipart HTTP integration for valid WAV audio |
| Speech output | Actual Piper HTTP integration returning validated PCM WAV, with local playback |
| Microphone | Push-to-talk with energy-based end-of-speech detection; optional acoustic wake detector with supplied ONNX weights |
| Wake phrase | The text prefix is configurable. Acoustic recognition of “Hey Jemm” requires a trained model; none is bundled |
| Council connection | Read-only physical sensor relay into existing Redis channels, plus spoken council recommendations |
| Local inference policy | `LOCAL_INFERENCE_ONLY=1` bypasses OmniRoute in active council inference; known Ollama cloud-route names and public model-server addresses are rejected |
| Durable command journal | Request ID + hash + result; repeated IDs do not repeat actuation; incomplete executions require state inspection |
| Service API | Loopback-only default; commands/audio require `SPEAKER_API_TOKEN`; WAV uploads are bounded |

The voice demo has its own durable device state. It does not pretend to update
the independently running 3D simulator. Use `home_assistant` mode to control
configured real entities. The sensor relay can feed those actual readings into
the existing dashboard and council.

This release does not implement far-field acoustic echo cancellation, barge-in,
speaker identification, custom wake-word training, physical camera inference,
or a device OTA update system. Input closes before response playback, so the
prototype is half-duplex. Energy VAD needs tuning for the room and microphone.
Thermostat confirmation means the reported **setpoint**, not that the room has
already reached that temperature. Locks and protective electrical switching are
outside this command registry.

## 1. Run the control path immediately

From the project root, with Python and the core dependencies installed:

```bash
python3 -m pip install -r speaker/requirements.txt
python3 -m speaker text "Hey Jemm, movie night"
python3 -m speaker text "turn off bedroom lights"
python3 -m speaker text "dim living room lights to 30 percent"
python3 -m speaker text "set living room thermostat to 24 degrees Celsius"
python3 -m speaker text "check living room lights"
```

These commands use the explicit demo adapter until you configure real devices.
You can pass `--state /path/to/state.sqlite3` **before** the subcommand to use a
different journal. Demo state survives process restarts. The command journal
stores a command hash and result; it does not store raw microphone audio.

## 2. Add local speech services

Download models once during setup. The following two servers keep their models
loaded, avoiding a model reload for every spoken command.

**Whisper:** build [whisper.cpp](https://github.com/ggml-org/whisper.cpp) following
its official instructions, download a speech model, then start its server:

```bash
/path/to/whisper.cpp/build/bin/whisper-server --host 127.0.0.1 --port 8081 -m /path/to/ggml-base.en.bin -t 4
```

The client sends 16-bit, mono, 16 kHz PCM WAV to `/inference`. See the
[server protocol](https://github.com/ggml-org/whisper.cpp/blob/master/examples/server/README.md).
Model size and thread count are deployment choices; no latency target is claimed.

**Piper:** follow the current [Piper HTTP API instructions](https://github.com/OHF-Voice/piper1-gpl/blob/main/docs/API_HTTP.md).
The documented interface used here is `POST /synthesize` with a JSON `text` field:

```bash
python3 -m pip install 'piper-tts[http]'
python3 -m piper_tts.download_voices en_US-lessac-medium
python3 -m piper_tts.http_server --host 127.0.0.1 --port 5000 -m en_US-lessac-medium
```

Match the Piper commands/API to the installed release; older Piper servers used
different entry points and endpoints. The configured client uses `/synthesize`.
It does not silently send speech to a hosted TTS provider.

Install the local audio packages and PortAudio appropriate to your OS:

```bash
python3 -m pip install -r speaker/requirements-audio.txt
python3 -m speaker devices
python3 -m speaker doctor
python3 -m speaker record --loop
```

Press Enter, wait for the tone, speak, and hear the response. Use `--device N`
after `record` to choose an input listed by `devices`. A WAV-file path also works:

```bash
python3 -m speaker wav /path/to/command.wav --speak
```

`doctor` distinguishes HTTP reachability from tested model readiness. It does not
claim speech is working just because a port answers.

## 3. Enable an acoustic wake phrase

The [openWakeWord project](https://github.com/dscripka/openWakeWord) documents
pretrained phrases and custom model training. Install it and its feature models
in a supported Python/OS environment; availability differs from the core runtime,
especially for newer Python versions and macOS. Then provide an existing ONNX
model for the phrase you have actually trained/tested:

```bash
python3 -m speaker listen --wake-model /path/to/hey_jemm.onnx
```

Changing `wake_phrase` in JSON only changes the text prefix; it does not train
acoustic recognition. The runtime never downloads weights while listening. Wake
detection happens locally; then it closes that stream, plays the ready tone,
captures the command, transcribes locally, executes and responds. Wait for the
tone before saying the command. Use push-to-talk until a custom model is ready.

## 4. Connect real devices and the eight roles

Copy `speaker/config.example.json` to the ignored `speaker.local.json`. Change
`mode` to `home_assistant`, replace the example entity IDs, aliases and scenes
with the home's actual entities, and set the local Home Assistant address. Put
`HOME_ASSISTANT_TOKEN` in `.env`, not in the JSON file or a commit. Use local-device
integrations; a local Home Assistant URL alone does not prove a vendor integration
works without its cloud.

```bash
python3 -m speaker --config speaker.local.json text "turn on bedroom lights"
python3 -m speaker --config speaker.local.json record --loop
```

In `.env`, set `LOCAL_INFERENCE_ONLY=1`, choose the **same locally installed model**
for `TRIAGE_MODEL` and `LOCAL_FALLBACK_MODEL`, and set `ENABLE_WHATSAPP=false` for
an offline installation. A local Beeper HTTP address still sends messages through
WhatsApp's internet service. No public provider models are downloaded by these
settings. Keep only the local weights your hardware can support.

Run the existing agents without generated household readings:

```bash
python3 main.py --no-simulation
```

In separate terminals, relay real configured sensors and announce recommendations:

```bash
python3 -m speaker --config speaker.local.json sensors
python3 -m speaker --config speaker.local.json council
python3 world_server.py
```

The relay only publishes mapped, available entities with matching units. Do not
run another sensor simulator on these same channels. The eight roles remain
available; camera assessment explicitly reports unavailable until a physical
camera integration exists. Spoken council output is a recommendation and does
not automatically execute text produced by an LLM.

## 5. Optional application API and Linux service

Set `SPEAKER_API_TOKEN` in the local environment before enabling command access:

```bash
python3 -m speaker --config speaker.local.json serve --port 8082
```

`GET /healthz` is read-only. `POST /v1/command` accepts `text` and an optional
`request_id`; `POST /v1/audio` accepts a raw WAV body with an optional
`X-Request-ID`. Both require `Authorization: Bearer <local token>`. The default
listener is `127.0.0.1`; no public network service is created. For an ESP32 room
satellite, use the [ESPHome voice architecture](https://esphome.io/components/voice_assistant/)
and a correctly provisioned local hub rather than guessing board-specific pins.

`deploy/home-brain-speaker.service.example` shows the Linux wake-mode service
boundary. Replace paths and configure audio-device permissions before enabling
it. A plain Bluetooth speaker is audio output; this Python runtime needs the
Mac, Linux hub, or embedded Linux processor that supplies the compute.

## Verification

```bash
python3 -m unittest discover -s tests -p 'test_*.py'
```

Tests cover repeated requests, restart persistence, concurrent retries, crash
reservations, rejected operations, device readback failures, partial scenes,
local endpoint policy, API authentication, WAV validation, real speech-service
HTTP formats, sensor mapping, local-only council routing and unavailable physical
cameras. Speech services and Home Assistant responses are protocol fixtures in
these tests. Actual microphones, model weights, appliances, and custom wake-word
accuracy require a field test; they have not been certified by a software test.
