"""Collect correlated council input without blocking the Redis subscription."""
import asyncio
import math
import os
from agents.base import BaseAgent
from agents.inference import infer
from bus import RedisBus, CH_ALERT, CH_COUNCIL, CH_DECISION
from datetime import datetime

MODEL = os.getenv("ORCHESTRATOR_MODEL", "gemini/gemini-3.8-flash")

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

    def __init__(self, bus: RedisBus, whatsapp, collection_window: float | None = None):
        super().__init__(bus)
        self.whatsapp = whatsapp
        self._pending: dict[str, dict] = {}
        self._decision_tasks: dict[str, asyncio.Task] = {}
        self.collection_window = float(collection_window if collection_window is not None
                                       else os.getenv("COUNCIL_WINDOW_SECONDS", "8"))
        if not math.isfinite(self.collection_window) or self.collection_window < 0:
            raise ValueError("COUNCIL_WINDOW_SECONDS must be a finite nonnegative number")

    async def on_event(self, channel: str, data: dict):
        if channel == CH_ALERT:
            if data.get("severity") not in ("HIGH", "CRITICAL"):
                return
            alert_id = data.get("alert_id")
            if not alert_id or alert_id in self._decision_tasks:
                return
            self._pending[alert_id] = {"alert": data, "verdicts": {}}
            # Return immediately so this agent can read the council messages
            # queued on its same Redis subscription during the collection window.
            self._decision_tasks[alert_id] = asyncio.create_task(self._collect_and_decide(alert_id))

        elif channel == CH_COUNCIL:
            if data.get("message_type") not in {
                "verdict", "pattern-analysis", "systems-analysis", "automation-suggestion"
            }:
                return
            ref = data.get("ref_alert_id", "")
            if ref in self._pending:
                agent = data.get("from_agent")
                content = data.get("content", "")
                if agent and content:
                    self._pending[ref]["verdicts"][agent] = f"[{agent}]: {content}"

    async def _collect_and_decide(self, alert_id: str):
        try:
            await asyncio.sleep(self.collection_window)
            await self._decide(alert_id)
        finally:
            self._pending.pop(alert_id, None)
            self._decision_tasks.pop(alert_id, None)

    async def stop(self):
        tasks = list(self._decision_tasks.values())
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        self._decision_tasks.clear()
        self._pending.clear()

    async def _decide(self, alert_id: str):
        if alert_id not in self._pending:
            return
        entry = self._pending.pop(alert_id)
        alert = entry["alert"]
        verdicts = entry["verdicts"]

        council_text = "\n\n".join(verdicts.values()) if verdicts else "No council input."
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
            delivered = await self.whatsapp.send(msg)

            await self.bus.publish(CH_DECISION, {
                "alert_id": alert_id,
                "decision": decision,
                "agents_consulted": len(verdicts),
                "responding_agents": list(verdicts),
                "inference_source": source,
                "notification_delivered": delivered is True,
                "timestamp": _now(),
            })

        except Exception as e:
            print(f"[{self.name}] decision pipeline error: {e}")
            await self.whatsapp.send(f"🚨 HOME BRAIN ERROR — alert {alert_id} could not be processed: {e}")
