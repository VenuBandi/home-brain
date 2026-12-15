"""
ChatGPT Analyst — behavioral pattern recognition role.
Routes: openai/gpt-4o (cloud) → phi4:latest (local fallback).
Specializes in occupancy patterns, routine learning, energy optimization.
"""
from agents.base import BaseAgent
from agents.inference import infer
from bus import RedisBus

SYSTEM = """You are GPT, the behavioral pattern analyst for a smart home AI council.
You specialize in: occupancy patterns, routine detection, energy optimization, and anomaly comparison against learned baselines.
Be concise. Focus on PATTERN deviations. Max 2 sentences."""

class GPTAnalyst(BaseAgent):
    name = "gpt-analyst"
    watches = [
        "home/alerts",
        "home/living_room/motion", "home/bedroom/motion",
        "home/energy/total_kwh", "home/energy/bill_estimate",
        "home/*/door",
    ]

    async def on_event(self, channel: str, data: dict):
        severity = data.get("severity", data.get("anomaly_detail", ""))
        if not data.get("anomaly") and "severity" not in data:
            return
        if data.get("severity") not in ("HIGH", "CRITICAL") and "alerts" not in channel:
            return

        summary = data.get("description", data.get("anomaly_detail", str(data)))[:200]
        content, source = await infer(
            "openai/gpt-4o",
            [
                {"role": "system", "content": SYSTEM},
                {"role": "user", "content": f"Event: {channel}\nData: {summary}\nPattern verdict?"},
            ],
            max_tokens=80,
        )
        await self.say(
            to="claude-orchestrator",
            message_type="pattern-analysis",
            content=f"[{source}] {content.strip()}",
            ref=data.get("alert_id", ""),
        )
