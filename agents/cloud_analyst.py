"""
Cloud analyst — deep reasoning via OmniRoute auto/best-reasoning.
Listens for HIGH/CRITICAL alerts, provides thorough analysis.
Routes to best available reasoning model (DeepSeek-R1, Claude, o3, etc.)
Fallback handled automatically by OmniRoute.
"""
from agents.base import BaseAgent
from agents.inference import infer
from bus import RedisBus, CH_ALERT, CH_COUNCIL

MODEL = "gemini/gemini-3.8-flash"  # auto/best-reasoning routes to stale antigravity; gemini confirmed working

ANALYST_PROMPT = """You are a home safety analyst for a smart home intelligence system.
A triage agent flagged this sensor event as {severity}.

Alert:
- Room: {room}
- Category: {category}
- Triage reasoning: {description}
- Raw sensor data: {raw}

Provide:
1. Severity confirmation (agree/disagree with "{severity}" and why)
2. Most likely cause (and 1-2 alternatives)
3. Immediate actions in priority order
4. Confidence: 0-100

Be concise — 4-6 sentences. The homeowner sees this in WhatsApp."""


class CloudAnalyst(BaseAgent):
    name = "cloud-analyst"
    watches = [CH_ALERT, CH_COUNCIL]

    async def on_event(self, channel: str, data: dict):
        if channel == CH_ALERT:
            if data.get("severity") not in ("HIGH", "CRITICAL"):
                return
            await self._analyze(data)

        elif channel == CH_COUNCIL:
            if data.get("to_agent") not in ("all", self.name):
                return
            if data.get("from_agent") == self.name:
                return
            if data.get("message_type") == "question":
                await self._answer(data)

    async def _analyze(self, alert: dict):
        try:
            result, source = await infer(
                model=MODEL,
                messages=[{"role": "user", "content": ANALYST_PROMPT.format(
                    severity=alert.get("severity"),
                    room=alert.get("room"),
                    category=alert.get("category"),
                    description=alert.get("description"),
                    raw=alert.get("raw_reading"),
                )}],
                max_tokens=350,
            )
            await self.say(
                to="claude-orchestrator",
                message_type="verdict",
                content=f"[{source}] {result}",
                ref=alert.get("alert_id", ""),
            )
        except Exception as e:
            print(f"[{self.name}] OmniRoute error: {e}")

    async def _answer(self, msg: dict):
        try:
            result, source = await infer(
                model=MODEL,
                messages=[{"role": "user", "content": msg.get("content", "")}],
                max_tokens=250,
            )
            await self.say(
                to=msg["from_agent"],
                message_type="verdict",
                content=f"[{source}] {result}",
                ref=msg.get("ref_alert_id", ""),
            )
        except Exception as e:
            print(f"[{self.name}] OmniRoute error: {e}")
