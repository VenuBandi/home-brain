# The realistic live world

The world is a furnished architectural cutaway built with Three.js. It uses the
existing /events, /inject/{scenario}, /messages, and /ping contracts.

## Run

    python3 world_server.py

Open <http://localhost:8080>. Start Redis and the existing main.py process in
their usual terminals to supply live simulated readings and real council output.
The HTML and static assets resolve relative to the server file, so launching
the world server from another working directory also works.

## What is in the house

- Living room: sectional sofa, rug, media console, television, ceiling fan and AC.
- Kitchen: cabinetry, countertop, induction hob, sink, island, stools and freezer.
- Bedroom: linen bed, bedside lamps, wardrobe, plants and AC.
- Basement: recessed utility section, laundry, boiler, plumbing and access stairs.
- Garage: parked vehicle, workbench, articulated door and eight-port network switch.
- Compound: garden, trees, planting beds, paving, perimeter wires, cameras and lamps.

Walls are sectioned to expose the interior. Roof, daylight/evening, camera reset
and render quality are independently controllable. Select a room in the model,
on its floating label, or in the left sidebar to inspect its telemetry.

Fire produces flames and smoke; leaks produce a floor-level puddle and ripples.
Electrical faults produce sparks. Intrusion events illuminate the perimeter and
activate camera scan cones; garage door sensors drive the door's physical pose.
An unlocked-but-closed door stays closed. Freezer faults and dry plants have
their own effects. AC operation drives the fan and visible airflow.

## Live sensors versus visual preview

**Live sensors** reads the real Redis-to-SSE bridge. Unreceived readings display
“Awaiting data.” Agent indicators mean that a matching council message has been
observed during this page session; they do not imply a separate health check.
Decisions render only when received. Scenario buttons POST to the real simulator.

**Visual preview** is a separately selected rehearsal mode, also available at
<http://localhost:8080/?preview=1>. It provides clearly labeled sample telemetry
and scripted council messages. It makes no inference, device-control, or WhatsApp
calls. Switching back to Live clears preview state and opens a new event stream.

The Guided demo runs Morning, Movie Night, Fire, Water, Intrusion, and Network.
Preview steps are 9.5 seconds apart. Live steps wait for the injection response
and then 15 seconds, allowing the existing council time to respond. Stop cancels
future steps; an already-submitted live scenario is not reversed.

The text command box routes supported scene/scenario names such as
“Hey Jemm, movie night.” It does not implement microphone transcription, TTS,
or arbitrary individual-device commands.

## Interview walkthrough

1. Start in the whole-house view and explain that these are simulated devices.
2. Select the kitchen to show appliance readings, then the basement for utilities.
3. Use Movie Night to show lighting and AC changes.
4. Trigger Fire or Water, then show the affected room and the council response.
5. Open System health to identify an overloaded PoE port and inspect circuit state.
6. Explain the distinction between raw sensor events, agent observations, and the
   orchestrator's final decision.

Use Live for the real council demonstration. Use the labeled preview as a visual
rehearsal or a fallback when Redis/providers are unavailable.

## Rendering and distribution

Three.js 0.165.0 and its controls/geometries are vendored under static/vendor.
Their MIT license is included. There are no model, font or texture CDN requests;
materials and textures are generated locally.

Static furniture sharing geometry/material is instanced. Animated doors, leaves,
fans, the pet, and cameras retain their own transforms. Balanced limits rendering
to 30 fps, pixel ratio to 1.5, and the shadow map to 1024². Cinematic allows 60 fps,
pixel ratio 2, and 2048² shadows. Actual frame rate depends on device/GPU load.

## Verification

Backend and installer tests contact no AI provider or WhatsApp service:

    python3 -m unittest discover -s tests -v

Optional browser smoke tests require Node and Playwright:

    node tests/world_browser_smoke.cjs

Set CHROME_PATH to an existing Chromium executable when needed, PYTHON to the
server's Python environment, and WORLD_SHOTS to choose a screenshot directory.
The runner starts and stops its own local test server.

To build the portable installer from this checkout:

    python3 tools/package_live_world.py /your/output/folder
