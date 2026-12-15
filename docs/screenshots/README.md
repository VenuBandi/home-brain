# Dashboard screenshots

These PNGs are actual browser screenshots of the running Home Brain dashboard,
captured with tools/capture_dashboard.cjs. Every image uses the application's
**Visual Preview** mode: readings are sample data and council messages are
scripted examples. The preview label is retained in every capture; the network
panel is captured on its own and includes an explicit Visual Preview note.

| File | What it shows |
| --- | --- |
| [overview.png](overview.png) | Whole-home view, room telemetry, energy panel, and council area |
| [movie-night.png](movie-night.png) | Evening scene lighting and sample device states |
| [fire-response.png](fire-response.png) | Kitchen fire effect and scripted example council response |
| [water-leak.png](water-leak.png) | Basement leak effect and affected-room readings |
| [network-health.png](network-health.png) | Eight-port PoE panel and a simulated port-4 overload |
| [mobile.png](mobile.png) | Responsive narrow-screen dashboard |

These are suitable for showing the interface and the simulated scenario flow.
They do not establish live cloud inference, actual camera recognition, physical
device control, or WhatsApp delivery. Separate Live-mode evidence should be
captured on the configured running machine; see [the demo guide](../DEMO.md).

The [capture manifest](capture-manifest.json) records browser information,
application file hashes, mode, and capture descriptions. It also states that
software WebGL was used; visible frame rates are not Mac performance benchmarks.

To reproduce:

```bash
npm ci
npx playwright install chromium
npm run screenshots
```

No AI provider, Redis daemon, or Beeper connection is needed for these captures.
