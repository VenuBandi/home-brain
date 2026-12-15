"""
Claude orchestrator — the final decision brain.
Listens to HIGH/CRITICAL alerts + council verdicts.
Synthesizes all agent opinions → posts decision to WhatsApp Agent Council group.
"""
import anthropic
import os
from agents.base import BaseAgent
from bus import RedisBus, CH_ALERT, CH_COUNCIL, CH_DECISION
from datetime import datetime

client = anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"])


ORCHESTRATOR_SYSTEM = """You are the Claude Brain — the orchestrator for a home intelligence system.
You receive alerts from sensor triage agents and deep analysis from local reasoning agents.
Your job is to:
1. Synthesize all available agent input
2. Make a clear decision: what should the homeowner do RIGHT NOW?
3. Format it for WhatsApp — clear, concise, actionable

Always end with:
ACTION REQUIRED: [yes/no]
CALL: [fire dept / police / handle yourself / monitor / false alarm]"""


DECISION_PROMPT = """Alert summary:
{alert_summary}

Agent council input:
{council_input}

Make a decision. The homeowner is waiting."""


def _now():
    return datetime.utcnow().isoformat() + "Z"


class ClaudeOrchestrator(BaseAgent):
    name = "claude-orchestrator"
    watches = [CH_ALERT, CH_COUNCIL]

    def __init__(self, bus: RedisBus, whatsapp):
        super().__init__(bus)
        self.whatsapp = whatsapp
        self._pending: dict[str, dict] = {}  # alert_id → {alert, verdicts[]}

    async def on_event(self, channel: str, data: dict):
        if channel == CH_ALERT:
            severity = data.get("severity", "LOW")
            if severity not in ("HIGH", "CRITICAL"):
                return
            alert_id = data.get("alert_id", "unknown")
            self._pending[alert_id] = {"alert": data, "verdicts": []}
            # Give agents 8 seconds to weigh in, then decide
            import asyncio
            await asyncio.sleep(8)
            await self._decide(alert_id)

        elif channel == CH_COUNCIL:
            if data.get("message_type") != "verdict":
                return
            ref = data.get("ref_alert_id", "")
            if ref in self._pending:
                self._pending[ref]["verdicts"].append(
                    f"[{data['from_agent']}]: {data['content']}"
                )

    async def _decide(self, alert_id: str):
        if alert_id not in self._pending:
            return
        entry = self._pending.pop(alert_id)
        alert = entry["alert"]
        verdicts = entry["verdicts"]

        council_text = "\n\n".join(verdicts) if verdicts else "No council input received."
        alert_summary = (
            f"Room: {alert.get('room')} | Category: {alert.get('category')} | "
            f"Severity: {alert.get('severity')}\n"
            f"Description: {alert.get('description')}"
        )

        try:
            response = client.messages.create(
                model="claude-opus-5-5",
                max_tokens=400,
                system=ORCHESTRATOR_SYSTEM,
                messages=[{"role": "user", "content": DECISION_PROMPT.format(
                    alert_summary=alert_summary,
                    council_input=council_text,
                )}]
            )
            decision = response.content[0].text

            # Post to WhatsApp Agent Council group
            msg = (
                f"🏠 *HOME BRAIN DECISION*\n"
                f"━━━━━━━━━━━━━━━━━━━━\n"
                f"⚠️ {alert.get('severity')} | {alert.get('category').upper()} | {alert.get('room')}\n\n"
                f"{decision}\n\n"
                f"━━━━━━━━━━━━━━━━━━━━\n"
                f"_Agents consulted: {len(verdicts)} | {_now()}_"
            )
            await self.whatsapp.send(msg)

            # Also publish to Redis decisions channel
            await self.bus.publish(CH_DECISION, {
                "alert_id": alert_id,
                "decision": decision,
                "agents_consulted": len(verdicts),
                "timestamp": _now(),
            })

        except Exception as e:
            print(f"[{self.name}] Claude API error: {e}")
