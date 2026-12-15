"""
Muse Agent — creative recovery + automation suggestion role.
Routes: oc/muse-spark-1.3 (cloud) → phi4:latest (local fallback).
Specializes in scene suggestions, automation rule creation, energy saving ideas.
"""
from agents.base import BaseAgent
from agents.inference import infer
from bus import RedisBus

SYSTEM = """You are Muse, the automation and creative suggestions specialist for a smart home AI council.
You specialize in: scene automation, energy saving rules, comfort optimization, smart-home choreography.
Be creative but practical. Suggest ONE concrete automation action. Max 2 sentences."""

class MuseAgent(BaseAgent):
    name = "muse"
    watches = [
        "home/alerts",
        "home/*/temperature", "home/*/humidity",
        "home/energy/bill_estimate",
        "home/compound/light_lux",
        "home/*/ac_status",
        "home/scenes/active_scene",
    ]

    async def on_event(self, channel: str, data: dict):
        if not data.get("anomaly") and "alerts" not in channel and "scenes" not in channel:
            return
        if data.get("severity") not in ("HIGH", "CRITICAL", "MEDIUM") and "alerts" not in channel:
            return

        summary = data.get("description", data.get("anomaly_detail", str(data)))[:200]
        content, source = await infer(
            "oc/muse-spark-1.3",
            [
                {"role": "system", "content": SYSTEM},
                {"role": "user", "content": f"Event: {channel}\nData: {summary}\nWhat automation rule or scene should activate?"},
            ],
            max_tokens=80,
        )
        await self.say(
            to="all",
            message_type="automation-suggestion",
            content=f"[{source}] {content.strip()}",
            ref=data.get("alert_id", ""),
        )
