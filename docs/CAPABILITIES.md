# Capability matrix

This table maps the original 22 use cases to the current prototype. Sensor,
device, and camera inputs are simulated throughout. "Implemented" below refers
to software behavior and integration code, not deployed physical equipment.

| # | Use case | Current prototype | Boundary / next step |
| --- | --- | --- | --- |
| 1 | Lights, fans, AC, speed control | Simulated device states and scene-driven visuals | Individual-device commands, fan-speed control, and hardware adapters |
| 2 | Voice assistant, talk-back, reminders, alarms | Typed scene/scenario commands | Microphone ASR, TTS, and reminder/alarm scheduling |
| 3 | Electrified perimeter and threat assessment | Disturbance events, camera cones, intrusion visualization, simulated camera context | Physical sensors and actual image-based person/animal/weapon assessment |
| 4 | Door-left-open or unlocked alerts | Simulated door/lock states and anomaly events | Complete elapsed-time policies and smart-lock integration |
| 5 | Room/outlet power monitoring | Simulated room power and circuit states | Per-outlet measurements from actual switches |
| 6 | Kitchen overload and fuse trip diagnosis | Overload/trip scenario events, sparks, and an AI diagnostic path | Physical fuse/circuit feedback and verified root-cause evaluation |
| 7 | Freezer temperature and compressor protection | Temperature ramp and simulated tripped-switch event | Validated compressor control and physical sensor integration |
| 8 | Compound lamps based on lux | Generated lux and lamp-brightness values with visible lamp states | Physical lighting control |
| 9 | Room temperature/humidity and HVAC learning | Threshold-based simulated AC behavior | Adaptive learning, persistent setpoints, and Meross integration |
| 10 | LAN/WiFi and eight PoE ports | Eight simulated loads, port-4 overload scenario, diagnostic panel | Real switch/router telemetry and device inventory |
| 11 | Plant moisture | Generated readings, dry-plant events and visual changes | Physical probes and irrigation control |
| 12 | Water leaks | Basement/kitchen event support and a visible basement leak | Physical probes and valve control |
| 13 | Pet monitoring | Simulated room-to-room location and an animated pet | Actual tracking and camera check-in |
| 14 | Scene troubleshooting | Scene state and AI suggestion components exist | Dedicated execution traces and failed-step diagnosis |
| 15 | Energy saving and bill estimates | Cumulative simulated kWh, estimated cost, AI suggestion role | Utility-data validation and measured savings |
| 16 | Thermostat/plugin integration | Temperature and AC state representation | External thermostat/plugin adapter |
| 17 | Fire alarm and camera assessment | Fire/smoke events, particles, simulated camera-context analysis, recommendation path | Actual camera recognition and validated response procedures; recommendations require human review |
| 18 | After-hours lock monitoring | Door states and alert/pattern-analysis components | Complete schedule-aware lock policy |
| 19 | Movie Night, Security, Away, Sleep, Morning | Event injections and dashboard visual demonstrations | Durable simulator/device-state ownership |
| 20 | Predictive pre-cooling/heating | Threshold-based simulated HVAC | Learned occupancy/temperature forecasting and predictive control |
| 21 | Smart-switch circuit tracing | Named simulated circuits and on/off/tripped values | Discovery and verified mapping of physical circuits |
| 22 | "Hey Jemm" command routing | Typed supported scene/scenario routing | Spoken wake word, ASR, TTS, and arbitrary device commands |

## Validation scope

The automated Python suite checks internal contracts and coordination using
stubbed transports. Browser checks exercise the running dashboard and feed
protocol-shaped fixtures into its Live stream handler. Gallery screenshots
are captured from Visual Preview. These checks do not prove external cloud
availability, physical-device performance, or WhatsApp delivery on a user's
machine. Live evidence should include matching alert IDs, model-source logs,
received decisions, and an actual notification receipt.
