# Jemm / Home Brain dashboard

Owner: Codex. Self-contained frontend and a loopback-only preview proxy. No build
step, npm install, model inference, remote fonts or CDN assets required.

## Preview on the Mac

```bash
python3 jemm/dashboard/preview.py --port 18766
```

Open **http://127.0.0.1:18766**. The fixed upstream is currently
`https://expanse-reprise-foyer.ngrok-free.dev`. Set a different explicit origin
with `--upstream https://NEW-SERVICE-ORIGIN` if the tunnel changes.

The local proxy avoids cross-origin browser restrictions without changing the
live Windows service. Loading the UI or selecting a quick action sends no command.
Press Send/Enter explicitly to POST `{"text":"..."}` to the live `/command` API.
Those commands are real requests, not preview simulations. There is no automatic
retry after an error or timeout; inspect Jemm before sending again. Quick actions
only prepare text. Activity is in memory for this tab, capped at 30 entries.

The home screen has separate TV and Humidifier tabs. TV preserves the existing
command composer and media shortcuts. Humidifier displays an explicit setup-needed
state; power, mode selection, mist on/off and device-light on/off are separate.
Current mode and mist/light state stay unknown until device readback is connected.
Controls are disabled until the actual device model and integration are known;
no mode names are invented. Switching tabs or opening setup
does not call the command API. Tabs support arrow keys and Home/End navigation.

## Observed API, 2026-12-17

One explicit user-authorized `open netflix` POST returned HTTP 200 with
`{"status":"ok"}`. This proves request acknowledgment, not TV playback, speech
output or device state. This live BaseHTTP service differs from the repository's
FastAPI Pi server. Do not assume its ASR, auth, request IDs or state routes match.
The dashboard distinguishes acknowledgment, simulated results, server-reported
completion, errors and unknown outcomes.

The existing live web page uses browser SpeechRecognition. This dashboard does
not invoke browser speech recognition, request microphone permission, or claim
local voice is connected. It provides text controls until an explicit local audio
transport is integrated. No physical device-state metrics are fabricated.

## Serving with the live application later

No live site has been changed. For same-origin deployment, the service owner must
serve index.html, styles.css, app.mjs and api.mjs from one origin while preserving
POST /command. Optional GET /_dashboard/config returns {"endpoint":".../command"};
GET /_dashboard/health returns {"reachable":true,"scope":"web_service"} after a
read-only service check. Without these helpers, commands still work same-origin,
but the connection check is unconfirmed. A health check never proves device state.

The preview binds only 127.0.0.1, accepts only local Host/same-origin browser
commands, permits only a fixed upstream, bounds bodies and refuses redirects.
It is not an authenticated public gateway. The supplied live URL accepted our
command without a token. Coordinate authentication with its owner before exposing
additional control capabilities. Do not put access tokens into static assets.

Keep the existing live app and audio process intact until this frontend is
reviewed and deployment is explicitly coordinated with Claude Windows.

## Verification

```bash
node --test jemm/dashboard/test_api.mjs
.venv/bin/python -m unittest discover -s jemm/dashboard -p 'test_preview.py'
```

The browser smoke test uses Chromium's debugging protocol and Node's built-in
WebSocket, requiring no Playwright installation. Start a **separate** headless
Chrome instance on debugging port 18768 with a dedicated temporary profile, then:

```bash
node jemm/dashboard/browser_smoke.mjs
```

It intercepts every /command request with fixtures: no real device command is
sent. Checks include initial/preset inactivity, safe text rendering, honest
acknowledgment, duplicate-submit prevention, HTTP failure handling, desktop/tablet/
phone layouts and connection dialog behavior. Screenshots are written outside the
repository to `/private/tmp/home-brain-dashboard-review/` by default.
