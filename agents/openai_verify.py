"""
OpenAI GPT-4o independent verifier.
Called by orchestrator for HIGH/CRITICAL fire or security alerts.
Provides a second opinion completely independent of local agents.
"""
from openai import AsyncOpenAI
import os
from agents.base import BaseAgent
from bus import RedisBus, CH_ALERT

client_oai = AsyncOpenAI(api_key=os.environ.get("OPENAI_API_KEY", ""))

VERIFY_PROMPT = """You are an independent home safety verifier.
A local sensor triage agent flagged this alert. Verify it.

Alert: {alert}

Is this alert credible? Rate confidence 0-100.
What is the most likely explanation?
What would you tell the homeowner to do right now?

Be direct and brief — 3-5 sentences max."""


class OpenAIVerify(BaseAgent):
    name = "gpt4o-verify"
    watches = [CH_ALERT]

    async def on_event(self, channel: str, data: dict):
        if data.get("severity") not in ("HIGH", "CRITICAL"):
            return
        if data.get("category") not in ("fire", "intruder", "power"):
            return
        if not os.environ.get("OPENAI_API_KEY"):
            print(f"[{self.name}] OPENAI_API_KEY not set, skipping")
            return

        try:
            response = await client_oai.chat.completions.create(
                model="gpt-4o",
                messages=[{"role": "user", "content": VERIFY_PROMPT.format(alert=str(data))}],
                max_tokens=200,
                temperature=0.1,
            )
            verdict = response.choices[0].message.content
            await self.say(
                to="claude-orchestrator",
                message_type="verdict",
                content=f"[GPT-4o independent verification] {verdict}",
                ref=data.get("alert_id", ""),
            )
        except Exception as e:
            print(f"[{self.name}] OpenAI error: {e}")
