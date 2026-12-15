"""
Orchestrator — final decision brain via OmniRoute aug/sonnet4.6 (Claude).
Collects council input, synthesizes, posts decision to WhatsApp Agent Council.
"""
import asyncio
from agents.base import BaseAgent
from agents.inference import infer
from bus import RedisBus, CH_ALERT, CH_COUNCIL, CH_DECISION
from datetime import datetime

MODEL = "gemini/gemini-3.8-flash"  # confirmed working via OmniRoute; fallback: phi4:latest

SYSTEM = """You are the Home Brain — final decision maker for a home safety system.
You receive sensor alerts and council opinions from multiple AI agents.
Your job: synthesize everything and tell the homeowner exactly what to do.

Format your response for WhatsApp. Be direct. 3-5 sentences max.
End with:
✅ ACTION: [monitor / handle yourself / call fire dept / call police / call plumber]
⚡ URGENCY: [now / within 5 min / within 1 hour / low]"""

DECISION_PROMPT = """Alert:
{alert_summary}

Agent council input ({n_verdicts} agents responded):
{council_input}

Make the final call."""


def _now():
    return datetime.utcnow().isoformat() + "Z"


class Orchestrator(BaseAgent):
    name = "claude-orchestrator"
    watches = [CH_ALERT, CH_COUNCIL]

    def __init__(self, bus: RedisBus, whatsapp):
        super().__init__(bus)
        self.whatsapp = whatsapp
        self._pending: dict[str, dict] = {}

    async def on_event(self, channel: str, data: dict):
        if channel == CH_ALERT:
            if data.get("severity") not in ("HIGH", "CRITICAL"):
                return
            alert_id = data.get("alert_id", "unknown")
            self._pending[alert_id] = {"alert": data, "verdicts": []}
            await asyncio.sleep(8)   # collect council input for 8 seconds
            await self._decide(alert_id)

        elif channel == CH_COUNCIL:
            if data.get("message_type") != "verdict":
                return
            ref = data.get("ref_alert_id", "")
            if ref in self._pending:
                agent = data.get("from_agent", "?")
                content = data.get("content", "")
                self._pending[ref]["verdicts"].append(f"[{agent}]: {content}")

    async def _decide(self, alert_id: str):
        if alert_id not in self._pending:
            return
        entry = self._pending.pop(alert_id)
        alert = entry["alert"]
        verdicts = entry["verdicts"]

        council_text = "\n\n".join(verdicts) if verdicts else "No council input."
        alert_summary = (
            f"Room: {alert.get('room')} | Category: {alert.get('category')} | "
            f"Severity: {alert.get('severity')}\n"
            f"{alert.get('description', '')}"
        )

        try:
            decision, source = await infer(
                model=MODEL,
                messages=[
                    {"role": "system", "content": SYSTEM},
                    {"role": "user", "content": DECISION_PROMPT.format(
                        alert_summary=alert_summary,
                        n_verdicts=len(verdicts),
                        council_input=council_text,
                    )},
                ],
                max_tokens=300,
                temperature=0.1,
            )
            print(f"[{self.name}] decision from {source}")

            msg = (
                f"🏠 *HOME BRAIN*\n"
                f"━━━━━━━━━━━━━━\n"
                f"⚠️ *{alert.get('severity')}* | {alert.get('category','').upper()} | _{alert.get('room')}_\n\n"
                f"{decision}\n\n"
                f"_Council: {len(verdicts)} agents · {_now()}_"
            )
            await self.whatsapp.send(msg)

            await self.bus.publish(CH_DECISION, {
                "alert_id": alert_id,
                "decision": decision,
                "agents_consulted": len(verdicts),
                "timestamp": _now(),
            })

        except Exception as e:
            print(f"[{self.name}] OmniRoute error: {e}")
            await self.whatsapp.send(f"🚨 HOME BRAIN ERROR — alert {alert_id} could not be processed: {e}")
