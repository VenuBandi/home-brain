# Changelog

## Prototype presentation update

- Added the furnished architectural dashboard and its locally vendored Three.js assets.
- Added actual browser screenshots, a reproducible capture tool, and capture provenance.
- Rewrote the README around implementation status, setup, architecture, and demo modes.
- Documented all 22 original use cases with their current prototype boundaries.
- Fixed council collection so the Redis subscriber receives opinions during the timer window.
- Linked behavioral, systems, and automation contributions to their source alerts.
- Counted distinct contributors and included inference source / notification outcome in decisions.
- Moved local model SDK calls off the asyncio loop and made Beeper HTTP calls asynchronous.
- Avoided local-model calls for clear/dry/normal event readings.
- Enabled Redis pattern subscriptions and closed subscriber resources on exit.
- Added regression checks and a Python CI workflow.
- Made installer checks and package generation independent of the original Git commit remaining in history.

The dashboard's demonstrated design and Balanced/Cinematic graphics controls
are retained. Live device inputs remain simulated; physical adapters, actual
camera recognition, speech I/O, and adaptive HVAC learning are future work.
