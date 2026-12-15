# Demonstrating the prototype

Use the dashboard mode label to explain the source of the readings and replies.
Physical devices and camera inputs are simulated in both modes.

## Four-minute walkthrough

1. Introduce Home Brain as a simulation-based home intelligence prototype.
   Explain the six rooms, Redis event bus, eight agent roles, and homeowner
   recommendation channel.
2. Open /?preview=1 for a repeatable visual walkthrough. Point out the Visual
   Preview banner and explain that its council responses are scripted.
3. Select Movie Night, then Water Leak, then Network. Show the room-specific
   effects, selected-room readings, eight PoE ports, and energy panel.
4. Switch to Live sensors with Redis, main.py, and the desired inference
   services running. Select one incident and follow its actual council events.
5. Show a corresponding WhatsApp notification only if one was actually
   delivered. Explain which model/provider answered from the source label or
   terminal logs, including any local fallback.

In the dashboard design demonstrated here, live injections accumulate. Make
Fire the last independent live scenario, or open a fresh page session before
another case. Preview's Reset button resets preview data only. A page refresh
clears browser state but is not a backend incident acknowledgement.

## Evidence to capture on the running Mac

| Evidence | What it demonstrates |
| --- | --- |
| Live-mode dashboard with current readings | Redis-to-browser updates from the simulator |
| Alert event and its alert_id | The incident entering the AI pipeline |
| Specialist response with matching ref_alert_id | Correlation of an opinion with that incident |
| Decision and responding_agents / inference_source | Which contributions were included and where inference ran |
| Newly received WhatsApp message for the same event | Actual external notification delivery |

Record the timestamp and incident ID when comparing screens and logs. Eight
configured roles do not imply that eight agents answered before a collection
deadline. The agents_consulted value reports the distinct contributors included.

## Capturing screenshots

The public gallery is reproducible using:

```bash
npm ci
npx playwright install chromium
npm run screenshots
```

The script captures the application itself; it does not generate replacement
imagery. All gallery PNGs retain the Visual Preview banner. They show sample
telemetry and scripted council examples, and make no external service calls.

For Live evidence, capture your own running Mac's dashboard and notification
receipt. Keep private tokens, unrelated chats, and personal information out of
public screenshots.

## Troubleshooting

| Symptom | Check |
| --- | --- |
| Port 8080 is occupied | Run Uvicorn on 8081 and use that same port in the browser |
| "Awaiting data" in Live | Check Redis, REDIS_HOST/REDIS_PORT, and the separately running main.py |
| An agent falls back locally | Check its logged inference source and the gateway configuration |
| Slow model responses | Local model size and concurrency affect memory and latency; the collection window is configurable |
| No WhatsApp notification | Check BEEPER_TOKEN, AGENT_COUNCIL_CHAT_ID, Beeper availability, and delivery status |
| Fire remains after selecting another live case | Previous injected smoke/heat remains in browser state; use a separate page session for an independent case |
