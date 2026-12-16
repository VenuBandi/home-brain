# Home Brain

**A multi-agent home intelligence prototype with a real-time 3D dashboard.**

Home Brain connects a simulated six-room home to a Redis event bus, specialized AI agents, an interactive Three.js world, and an optional WhatsApp notification bridge. It is a software prototype for studying event-driven monitoring, agent coordination, and human-readable recommendations.

![Home Brain architectural cutaway and telemetry dashboard](docs/screenshots/overview.png)

*Screenshot of the running application in Visual Preview. Sensor values are sample data and council responses are scripted in this mode. [Screenshot gallery and provenance](docs/screenshots/README.md).*

[Architecture](docs/ARCHITECTURE.md) · [Capabilities and boundaries](docs/CAPABILITIES.md) · [Demo guide](docs/DEMO.md) · [Dashboard controls](docs/LIVE_WORLD.md)

## Local speaker prototype

The optional [local speaker runtime](docs/SPEAKER.md) adds push-to-talk audio,
Whisper/Piper speech-service adapters, named-device commands and scenes, a real
Home Assistant control adapter with device-state readback, and spoken council
recommendations. `python3 -m speaker text "Hey Jemm, movie night"` runs the
explicitly labeled, persistent software demo without speech models or devices.
Acoustic wake-word mode requires a supplied trained model. This is Home Brain
prototype software for a Mac/Linux home hub, not Jemm Arc firmware.

For physical sensor inputs, use `main.py --no-simulation` with the configured
Home Assistant sensor relay. Local-only model routing and offline notification
settings are documented in the speaker guide. Physical microphones, actual
speech models, and installed appliances still require on-device validation.

## Explore the dashboard

| Incident visualization | Scene choreography |
| --- | --- |
| ![Simulated kitchen fire in Visual Preview](docs/screenshots/fire-response.png) | ![Movie Night lighting in Visual Preview](docs/screenshots/movie-night.png) |
| Smoke, heat, and the affected room alongside scripted example responses. | Evening lighting, dimmed lamps, and a sample AC state. |

| Utility monitoring | Network diagnostics |
| --- | --- |
| ![Basement water leak in Visual Preview](docs/screenshots/water-leak.png) | ![Eight-port PoE panel in Visual Preview](docs/screenshots/network-health.png) |
| Floor-level water and room-specific sensor readings. | A simulated overload on PoE port 4 and room circuit states. |

**All gallery images use the labeled Visual Preview.** They demonstrate the interface and scenario behavior; they are not evidence of live model inference or WhatsApp delivery.

## How it works

1. A Python simulator continuously publishes room and infrastructure readings to Redis.
2. Local triage evaluates relevant anomalies and publishes alerts.
3. Specialist agents contribute analysis through shared council channels.
4. The orchestrator collects responses linked to the same alert within a configurable window and produces a recommendation.
5. FastAPI streams events to the dashboard using Server-Sent Events. The optional Beeper integration sends recommendations to the configured WhatsApp group.

Eight agent roles cover local triage, behavioral analysis, systems diagnosis, automation suggestions, deeper event analysis, a quick second opinion, simulated camera-context assessment, and orchestration. Roles can use cloud routes through OmniRoute or configured local Ollama fallbacks. A displayed role name does not prove that a particular cloud provider answered; agent messages and decision events include the inference source when available.

## What runs today

| Component | Implemented behavior | Prototype boundary |
| --- | --- | --- |
| Home simulation | Living room, kitchen, bedroom, basement, garage, and compound | Generated sensor readings; physical devices are future work |
| Live dashboard | Redis → FastAPI → SSE → browser; room telemetry and council events | Requires the simulation and agent processes for live data |
| Scenario controls | Fire, intrusion, leaks, power overload, plants, freezer, PoE, and five scenes | Publishes simulated events; live injections can accumulate |
| AI pipeline | Actual model-call code, local fallback, correlated council collection | Provider access, model availability, and response time depend on local setup |
| Camera context | Structured simulated scene descriptions analyzed by an LLM | No actual image/video recognition yet |
| Notifications | Beeper HTTP integration for the configured WhatsApp group | Requires credentials, Beeper, and a reachable destination |
| Voice/text commands | Typed dashboard routing; optional local speaker with microphone capture, ASR/TTS adapters, scenes and Home Assistant control | Speech models, custom wake weights and physical devices need installation and field testing |
| HVAC and energy | Threshold-based simulated AC states, cumulative kWh, estimated cost | Adaptive learning and physical actuation are future work |

The [capability matrix](docs/CAPABILITIES.md) maps the original 22 use cases to their current implementation status.

## Try the visual prototype

Requires Python 3.11 or later. This route needs no running Redis, model server, cloud key, or WhatsApp connection.

```bash
git clone https://github.com/VenuBandi/home-brain.git
cd home-brain
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m uvicorn world_server:app --host 127.0.0.1 --port 8081
```

Open **http://localhost:8081/?preview=1**. Select rooms, rotate the house, try Movie Night, and run the Guided demo. Visual Preview is explicitly labeled and uses sample telemetry and scripted council messages. It sends no scenario commands, inference requests, or WhatsApp messages.

## Run the live simulation and agents

Keep the world-server terminal running. Start Redis and Ollama separately using your normal installation. On macOS, Redis can be started with `brew services start redis`.

For a fresh clone, prepare the environment and download a small local model:

```bash
cp .env.example .env
ollama pull nemotron-mini
```

The example configuration uses that model for local triage and as a shared fallback. Set `LOCAL_FALLBACK_MODEL` to another installed model when appropriate. Cloud routes are configured in the agent modules; provider accounts and model access are managed through OmniRoute. Set `OMNIROUTE_KEY` in your private `.env` to enable the gateway.

In a second terminal:

```bash
cd home-brain
source .venv/bin/activate
python main.py
```

Open **http://localhost:8081** and select **Live sensors**. Actual Redis events drive readings and effects, and received council messages appear in the feed. Agent dots indicate messages observed in this page session, not verified service health.

For optional WhatsApp delivery, set `BEEPER_TOKEN` and `AGENT_COUNCIL_CHAT_ID` in `.env`. `python main.py --find-council` looks up the configured group through Beeper. `main.py` sends a startup message when the destination is configured. Decisions record whether the notification transport reported success.

See the [demo guide](docs/DEMO.md) for a short walkthrough and an evidence checklist.

## Engineering details

| Layer | Technology |
| --- | --- |
| Simulation and agents | Python, asyncio, typed dataclass messages |
| Internal events | Redis Pub/Sub |
| Model access | Ollama and the OpenAI-compatible OmniRoute gateway |
| API and browser stream | FastAPI, Uvicorn, Server-Sent Events |
| Dashboard | HTML, CSS, JavaScript, Three.js/WebGL, OrbitControls |
| Notifications | Async HTTP calls to Beeper Desktop |

The dashboard uses locally vendored Three.js assets and generated materials. No JavaScript build step is needed to run it. Third-party licensing is included under [static/vendor](static/vendor/THREE-LICENSE.txt).

The orchestrator keeps its Redis subscription responsive while a collection task waits for opinions. Specialist messages carry alert references, repeated responses from the same agent are counted once, and local model calls run outside the asyncio event loop. The default collection window is eight seconds; slow responses arriving after it are not included. See [architecture and event contracts](docs/ARCHITECTURE.md).

## Verification and screenshots

Run the Python regression checks:

```bash
python -m unittest discover -s tests -v
```

They cover the API/event bridge, portable installer, council collection, alert correlation, local-inference responsiveness, subscription patterns, and notification outcomes. Redis, model calls, and Beeper transports are stubbed in these tests. They do not certify external provider connectivity or delivery on a user's Mac.

Optional browser checks and screenshot capture:

```bash
npm ci
npx playwright install chromium
npm run test:browser
npm run screenshots
```

Node is only needed for these development tools. Set `CHROME_PATH` to an existing Chromium binary or `PYTHON` to the server's Python executable if necessary. The capture script starts a local server, operates the real dashboard in Visual Preview, and saves PNGs plus a provenance manifest. No model or WhatsApp calls are made.

## Current limits and next steps

Live incident injections retain their simulated sensor states; use separate page sessions when demonstrating independent incidents. Scene injections illustrate device-state events, and the simulator can later publish its own baseline states. Persistent device control, real camera inputs, speech I/O, adaptive HVAC learning, and durable event replay remain development work. Recommendations are displayed for human review.

**Author:** Venu Bandi
