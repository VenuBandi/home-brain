"""
Cloud fast triage — OmniRoute auto/best-fast (Groq-backed, sub-second).
Supplements Ollama local triage with a cloud second opinion for borderline events.
Only fires on MEDIUM+ events that local triage flagged.
"""
from agents.base import BaseAgent
from agents.inference import infer
from bus import RedisBus, CH_ALERT

MODEL = "auto/best-fast"

FAST_PROMPT = """Home sensor alert: {description}
Room: {room} | Category: {category} | Severity claimed: {severity}

Do you agree with this severity rating? In 2 sentences: verdict + one action."""


class CloudFast(BaseAgent):
    name = "cloud-fast"
    watches = [CH_ALERT]

    async def on_event(self, channel: str, data: dict):
        if data.get("severity") not in ("MEDIUM", "HIGH", "CRITICAL"):
            return
        try:
            result, source = await infer(
                model=MODEL,
                messages=[{"role": "user", "content": FAST_PROMPT.format(
                    description=data.get("description", ""),
                    room=data.get("room", ""),
                    category=data.get("category", ""),
                    severity=data.get("severity", ""),
                )}],
                max_tokens=100,
                temperature=0.0,
            )
            await self.say(
                to="claude-orchestrator",
                message_type="verdict",
                content=f"[{source} quick-check] {result}",
                ref=data.get("alert_id", ""),
            )
        except Exception as e:
            print(f"[{self.name}] OmniRoute error: {e}")
