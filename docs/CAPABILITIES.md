# Capability matrix

This table maps the original 22 use cases to the current prototype. The original
dashboard uses simulated sensor, device, and camera inputs. "Implemented" below
refers to software behavior and integration code, not validated physical equipment.

The matrix below describes the original dashboard simulation. The optional
[speaker runtime](SPEAKER.md) now supplies microphone capture, speech-service
adapters, device/scene commands, a Home Assistant adapter and a physical sensor
relay. Its default mode remains an explicitly labeled software demo. Physical
equipment and speech models have not been field-validated by the test suite.

| # | Use case | Current prototype | Boundary / next step |
| --- | --- | --- | --- |
| 1 | Lights, fans, AC, speed control | Simulated scene visuals; optional speaker light/fan on/off, brightness and thermostat-setpoint commands through Home Assistant | Fan-speed control, more device types and hardware validation |
| 2 | Voice assistant, talk-back, reminders, alarms | Typed commands plus optional microphone capture, local ASR/TTS adapters and spoken responses | Reminder/alarm scheduling, far-field tuning and installed-model validation |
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
| 22 | "Hey Jemm" command routing | Typed/spoken supported commands; optional acoustic wake detection when a trained model is supplied | Custom wake-model training, far-field validation and commands beyond the configured registry |

## Validation scope

The automated Python suite checks internal contracts and coordination using
stubbed transports, including speech and Home Assistant protocol fixtures. Browser checks exercise the running dashboard and feed
protocol-shaped fixtures into its Live stream handler. Gallery screenshots
are captured from Visual Preview. These checks do not prove external cloud
availability, physical-device performance, or WhatsApp delivery on a user's
machine. Live evidence should include matching alert IDs, model-source logs,
received decisions, and an actual notification receipt.
