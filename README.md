# Home Brain

A local, privacy-first home intelligence system powered by 8 specialized AI agents. All inference runs on-device — no cloud required.

Built to understand the problem space for real-time home AI: sensor fusion, multi-agent decision making, voice commands, and live 3D visualization.

![Architecture](docs/architecture.png)

## What it does

Home Brain monitors a home in real time — temperature, motion, smoke, humidity, power, network, cameras — and routes events through a pipeline of specialized AI agents. Each agent watches specific channels, makes decisions, and passes context to the next agent. A final orchestrator approves actions and sends alerts.

**22 real automation use cases including:**
- HVAC auto-learning (turns AC on when temp exceeds learned setpoint)
- Energy accumulation + bill estimation in real time
- PoE network port diagnostics (8-port monitoring, overload detection)
- Compound perimeter security with electrification status
- Pet location tracking across rooms
- Scene management (Movie Night, Sleep, Away, Morning, Security)
- Freezer temperature anomaly + automatic circuit cutoff
- Plant moisture alerts with smart switch control
- Voice command interface ("Hey Jemm, movie night")

## Architecture

```
Redis pub/sub (home/<room>/<sensor>)
        │
        ├── OllamaTriage       local  nemotron-mini    — first responder, sensor anomaly detection
        ├── CloudFast          cloud  auto/best-fast   — quick second opinion
        ├── CloudAnalyst       cloud  gemini-3.8-flash — deep pattern analysis
        ├── VisionAgent        cloud  vision model     — camera frame verification
        ├── GPTAnalyst         cloud  gpt-4o           — behavioral pattern analysis
        ├── NvidiaAnalyst      cloud  nemotron-3       — systems + circuit diagnosis
        ├── MuseAgent          cloud  muse-spark       — routine learning + suggestions
        └── Orchestrator       cloud  —                — final decision → WhatsApp alert
```

All cloud agents fall back to local Ollama (phi4, deepseek-r1:14b) automatically when cloud is unavailable. The system runs fully offline.

## Tech stack

| Layer | Technology |
|---|---|
| Event bus | Redis pub/sub |
| Local inference | Ollama (phi4, deepseek-r1:14b, nemotron-mini) |
| Cloud inference | OmniRoute gateway (OpenAI, Gemini, NVIDIA, Muse) |
| API server | FastAPI + uvicorn |
| Real-time bridge | Server-Sent Events (SSE) |
| 3D visualization | Three.js + UnrealBloom post-processing |
| Alerts | Beeper MCP → WhatsApp |
| Camera | SimulatedCamera (swap for real RTSP stream) |

## 3D visualization

Live 3D world at `http://localhost:8080` — glass rooms with neon wireframe edges, bloom post-processing, animated particle systems for fire and water events, real-time sensor data, and an Auto Demo mode that cycles through all 7 scenarios.

## Quickstart

**Prerequisites:** Redis, Ollama, Python 3.11+

```bash
# 1. Clone and install
git clone https://github.com/VenuBandi/home-brain
cd home-brain
pip install -r requirements.txt

# 2. Start Redis
brew services start redis   # macOS
# or: redis-server

# 3. Pull local models
ollama pull phi4
ollama pull nemotron-mini
ollama pull deepseek-r1:14b

# 4. Configure
cp .env.example .env
# Edit .env — add API keys if you want cloud agents (optional, local works without them)

# 5. Start the 3D world server
python3 world_server.py

# 6. Start agents + simulation (new terminal)
python3 main.py

# 7. Open the live world
open http://localhost:8080
```

## Scenario injection

Trigger any scenario from the browser UI or directly:

```bash
curl -X POST http://localhost:8080/inject/fire
curl -X POST http://localhost:8080/inject/movie_night
curl -X POST http://localhost:8080/inject/intruder
curl -X POST http://localhost:8080/inject/poe
```

Available: `fire`, `intruder`, `power`, `water`, `plant`, `freezer`, `movie_night`, `security`, `away`, `sleep`, `morning`, `poe`

## Agent Council API

Any external agent (or AI) can join the council over HTTP:

```bash
# Post a message to the council
curl -X POST http://localhost:8080/speak \
  -H "Content-Type: application/json" \
  -d '{"agent":"chatgpt","message":"Unusual motion pattern in living room.","type":"observation"}'

# Read the last 20 council messages
curl http://localhost:8080/messages

# Health check
curl http://localhost:8080/ping
```

## Project structure

```
home-brain/
├── agents/
│   ├── base.py              # BaseAgent ABC — watches, on_event(), raise_alert(), say()
│   ├── ollama_triage.py     # Local first-responder (nemotron-mini)
│   ├── cloud_analyst.py     # Deep analysis (gemini)
│   ├── cloud_fast.py        # Quick second opinion
│   ├── vision_agent.py      # Camera verification
│   ├── gpt_analyst.py       # Behavioral patterns (gpt-4o)
│   ├── nvidia_analyst.py    # Systems + circuit diagnosis
│   ├── muse_agent.py        # Automation suggestions
│   ├── orchestrator.py      # Final decision + WhatsApp alert
│   └── inference.py         # OmniRoute → Ollama fallback router
├── simulation/
│   ├── world.py             # Full simulated home (22 use cases, 3s tick)
│   ├── scenarios.py         # Scenario injection functions
│   ├── sensors.py           # Sensor data models
│   └── cameras.py           # Simulated camera feed
├── bus/                     # Redis pub/sub event bus + typed message models
├── comms/                   # WhatsApp messenger (Beeper MCP)
├── static/world.html        # Three.js 3D live world (bloom, particles, SSE)
├── world_server.py          # FastAPI server (SSE, /inject, /speak, /messages)
└── main.py                  # Entrypoint — wires all agents + simulation
```

## Design principles

- **Local-first**: OllamaTriage runs fully offline. Cloud agents enhance but are never required.
- **Event-driven**: Redis pub/sub decouples sensors from agents. Any agent can be added or removed without changing others.
- **Typed messages**: `AlertEvent` and `CouncilMessage` are Pydantic models — no stringly-typed bus payloads.
- **No leakage**: Agents receive only information timestamped at or before their decision point.
- **Graceful degradation**: Every cloud model has an Ollama fallback. The system runs on a laptop with no internet.

## Author

Venu Bandi — github.com/VenuBandi
