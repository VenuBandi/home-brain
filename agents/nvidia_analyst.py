"""
NVIDIA Nemotron Analyst — structural / systems reasoning role.
Routes: cfp/nvidia/nemotron-3-120b-a12b (cloud) → deepseek-r1:14b (local fallback).
Specializes in network/power topology, PoE port diagnosis, circuit tracing.
"""
from agents.base import BaseAgent
from agents.inference import infer
from bus import RedisBus

SYSTEM = """You are Nemotron, the systems & infrastructure analyst for a smart home AI council.
You specialize in: network topology, PoE port overloads, electrical circuit tracing, smart-switch state.
Be concise. Identify the ROOT CAUSE component. Max 2 sentences."""

class NvidiaAnalyst(BaseAgent):
    name = "nvidia-nemotron"
    watches = [
        "home/network/poe_port_1", "home/network/poe_port_2",
        "home/network/poe_port_3", "home/network/poe_port_4",
        "home/network/poe_port_5", "home/network/poe_port_6",
        "home/network/poe_port_7", "home/network/poe_port_8",
        "home/network/poe_load",
        "home/*/power_watts", "home/*/smart_switch",
        "home/alerts",
    ]

    async def on_event(self, channel: str, data: dict):
        if not data.get("anomaly") and "alerts" not in channel:
            return
        if data.get("severity") not in ("HIGH", "CRITICAL") and "alerts" not in channel:
            return

        summary = data.get("description", data.get("anomaly_detail", str(data)))[:200]
        content, source = await infer(
            "cfp/nvidia/nemotron-3-120b-a12b",
            [
                {"role": "system", "content": SYSTEM},
                {"role": "user", "content": f"Event: {channel}\nData: {summary}\nSystems verdict?"},
            ],
            max_tokens=80,
        )
        await self.say(
            to="claude-orchestrator",
            message_type="systems-analysis",
            content=f"[{source}] {content.strip()}",
            ref=data.get("alert_id", ""),
        )
