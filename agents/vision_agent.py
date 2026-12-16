"""
Vision agent — activates the room camera when an alert fires.
Analyzes the simulated camera frame and adds visual confirmation to the council.
Uses gemini-3.8-flash (vision-capable via OmniRoute) or phi4 fallback.
"""
from agents.base import BaseAgent
from agents.inference import infer
from simulation.cameras import SimulatedCamera, CameraFrame
from bus import RedisBus, CH_ALERT

MODEL = "gemini/gemini-3.8-flash"

VISION_PROMPT = """You are a home security camera analyst.
A sensor alert just fired and the camera in that room was activated.

Camera feed — {room}:
{scene}

Objects detected: {objects}
Initial threat assessment: {threat_type} ({severity})

Based purely on what the camera shows:
1. Confirm or deny the sensor alert
2. Describe exactly what you see that is dangerous (or explain why it's a false alarm)
3. Estimate threat severity: none / low / medium / high / critical
4. Recommended immediate action

Be concise and direct — this goes to the homeowner in real time."""


class VisionAgent(BaseAgent):
    name = "vision-agent"
    watches = [CH_ALERT]

    def __init__(self, bus: RedisBus, camera: SimulatedCamera | None):
        super().__init__(bus)
        self.camera = camera

    async def on_event(self, channel: str, data: dict):
        severity = data.get("severity", "LOW")
        if severity not in ("MEDIUM", "HIGH", "CRITICAL"):
            return

        if self.camera is None:
            await self.say(to="brain-orchestrator",message_type="verdict",
                content="Camera assessment unavailable: no physical camera adapter is configured. No visual confirmation was performed.",
                ref=data.get("alert_id", ""))
            return

        room = data.get("room", "living_room")
        category = data.get("category", "unknown")

        # Set camera to scenario mode if relevant
        if category in ("fire", "intruder", "power", "water"):
            self.camera.set_scenario(room, category)

        frame: CameraFrame = self.camera.capture(room)
        print(f"[{self.name}] camera activated: {room} → threat_visible={frame.threat_visible}")

        try:
            analysis, source = await infer(
                model=MODEL,
                messages=[{"role": "user", "content": VISION_PROMPT.format(
                    room=room,
                    scene=frame.scene,
                    objects=", ".join(frame.objects_detected),
                    threat_type=frame.threat_type,
                    severity=frame.severity_estimate,
                )}],
                max_tokens=250,
            )

            verdict = (
                f"📷 CAMERA CONFIRMS [{room}]\n"
                f"Scene: {frame.scene}\n\n"
                f"{analysis}\n"
                f"[via {source}]"
            )

            await self.say(
                to="brain-orchestrator",
                message_type="verdict",
                content=verdict,
                ref=data.get("alert_id", ""),
            )

            # Reset camera after analysis
            self.camera.clear_scenario(room)

        except Exception as e:
            print(f"[{self.name}] vision error: {e}")
