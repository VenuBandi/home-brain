# Architecture and event contracts

Home Brain separates simulated devices, asynchronous event transport, model
inference, recommendations, and visualization. The current inputs come from a
software simulation by default; the event bus and application integrations are real code.
The optional [speaker runtime](SPEAKER.md) adds a physical Home Assistant sensor
relay, named-device control with readback, and local speech adapters. Run the
council with `--no-simulation` when using that relay. Camera assessment reports
unavailable in this mode until a physical camera integration is implemented.

```mermaid
flowchart TB
    Sim["Python home simulation"] --> Sensors["Redis sensor channels"]
    Sensors --> Triage["Local triage"]
    Triage --> Alerts["Redis: home/alerts"]
    Alerts --> Specialists["Six specialist roles"]
    Alerts --> Orchestrator["Orchestrator"]
    Specialists --> Council["Redis: home/council"]
    Council --> Orchestrator
    Orchestrator --> Decisions["Redis: home/decisions"]
    Orchestrator --> Beeper["Beeper / WhatsApp"]
    Sensors --> Bridge["FastAPI SSE bridge"]
    Alerts --> Bridge
    Council --> Bridge
    Decisions --> Bridge
    Bridge --> Dashboard["Three.js dashboard"]
    Dashboard --> Injector["Scenario POST endpoint"]
    Injector --> Sensors
```

## Agent roles

| Role | Active module | Responsibility |
| --- | --- | --- |
| Local triage | agents/ollama_triage.py | Filter relevant sensor anomalies and ask a local model for an assessment |
| Behavioral analyst | agents/gpt_analyst.py | Contribute a pattern-oriented opinion on alerts |
| Systems analyst | agents/nvidia_analyst.py | Diagnose circuit and network context |
| Automation specialist | agents/muse_agent.py | Suggest an automation or scene response |
| Deep analyst | agents/cloud_analyst.py | Contribute severity, cause, and action analysis |
| Quick second opinion | agents/cloud_fast.py | Give a short severity/action check |
| Camera-context analyst | agents/vision_agent.py | Analyze a simulated camera description supplied as text |
| Orchestrator | agents/orchestrator.py | Collect correlated opinions and generate a recommendation |

These are roles, not a guarantee that eight distinct model providers run on
every event. Specialists may share a local fallback. Provider routing depends
on the gateway and installed models. Older alternative agent modules remain in
the source tree; main.py instantiates the eight modules above.

## Event contracts

Messages use Python dataclasses and JSON serialization in bus/redis_bus.py.

| Channel | Main fields | Producer / consumer |
| --- | --- | --- |
| home/&lt;room&gt;/&lt;sensor&gt; | room, sensor_type, value, unit, timestamp, anomaly, anomaly_detail | Simulator or injector → subscribed agents and dashboard |
| home/alerts | source_agent, severity, category, room, description, raw_reading, alert_id, timestamp | Triage → specialists and orchestrator |
| home/council | from_agent, to_agent, message_type, content, ref_alert_id, timestamp | Agents → council subscribers and dashboard |
| home/decisions | alert_id, decision, agents_consulted, responding_agents, inference_source, notification_delivered, timestamp | Orchestrator → dashboard and other subscribers |

Example sensor event:

```json
{
  "room": "kitchen",
  "sensor_type": "smoke",
  "value": "detected",
  "unit": "event",
  "timestamp": "2026-12-15T17:00:00Z",
  "anomaly": true,
  "anomaly_detail": "simulated smoke event"
}
```

The SSE bridge wraps messages as an object with channel and data fields. The
browser uses the sensor value to update effects; an animated flame itself is
not an AI verdict. The council feed displays separate backend messages.

## Council collection

When a HIGH or CRITICAL alert arrives, the orchestrator starts a background
collection task and immediately returns to its Redis subscription. This lets
it receive opinions while the collection timer runs. The timer defaults to
eight seconds and can be changed with COUNCIL_WINDOW_SECONDS.

Opinions must carry the matching ref_alert_id. Supported contribution types
are verdict, pattern-analysis, systems-analysis, and automation-suggestion.
The latest contribution from each agent is retained, so repeated replies do
not inflate the agent count. Concurrent incidents have independent collections.
Responses received after the window closes are not included in that decision.
Shutdown cancels pending collection tasks before closing the event bus.

GPT, NVIDIA, and Muse contributions now include the alert reference. The
previous blocking timer could prevent council messages from being consumed;
tests/test_council.py reproduces the dispatch order and checks the corrected
behavior with stubbed inference and notification transports.

## Inference and notification behavior

agents/inference.py attempts an OpenAI-compatible OmniRoute call and then a
local Ollama fallback. LOCAL_FALLBACK_MODEL optionally chooses one installed
model for all fallbacks. Local SDK calls run in a worker thread to keep the
asyncio loop responsive. This does not remove the model's CPU or memory cost.

Beeper calls use asynchronous HTTP. A decision records whether the transport
reported successful delivery; a missing chat ID returns false. A successful
transport response is distinct from a human reading the WhatsApp message.

## Browser modes

| Mode | Data source | Model calls | WhatsApp calls |
| --- | --- | --- | --- |
| Live sensors | Redis events streamed through /events | Made by separately running agents | Made by the separately running notification integration when configured |
| Visual Preview | Browser-generated sample values | None | None |

Preview council messages are explicitly scripted. Returning to Live clears
preview state. Agent dots record received messages, not uptime checks.

## Persistence and device state

Redis Pub/Sub is transient: subscribers do not automatically replay missed
events. The bridge's /messages route holds a small in-memory log of messages
posted through /speak; it is not a durable history of the whole council.

Scenario injections publish sensor events. They do not update all internal
state owned by the separately running simulator, which can subsequently emit
its baseline state. Persistent scene control, incident acknowledgement, event
replay, and physical adapters remain future work.
