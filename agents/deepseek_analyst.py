"""
Deep reasoning agent using deepseek-r1:14b.
Listens on the council channel for HIGH/CRITICAL alerts and provides
detailed analysis with chain-of-thought reasoning.
Runs locally — no data leaves the Mac.
"""
import ollama
from agents.base import BaseAgent
from bus import RedisBus, CH_ALERT, CH_COUNCIL


ANALYST_PROMPT = """You are a deep home safety analyst. A triage agent flagged this as {severity}.

Alert details:
- Room: {room}
- Category: {category}
- Triage reasoning: {description}
- Raw sensor reading: {raw}

Your job: provide a thorough analysis.
1. Confirm or downgrade the severity
2. Identify what is likely happening (and what else could cause this)
3. Recommend specific actions in priority order
4. State what information you would need to be more certain

Be concise but thorough. This goes to the human homeowner."""


class DeepSeekAnalyst(BaseAgent):
    name = "deepseek-analyst"
    watches = [CH_ALERT, CH_COUNCIL]

    async def on_event(self, channel: str, data: dict):
        if channel == CH_ALERT:
            severity = data.get("severity", "LOW")
            if severity not in ("HIGH", "CRITICAL"):
                return
            await self._analyze(data)

        elif channel == CH_COUNCIL:
            if data.get("to_agent") not in ("all", self.name):
                return
            if data.get("from_agent") == self.name:
                return
            if data.get("message_type") == "question":
                await self._answer_question(data)

    async def _analyze(self, alert: dict):
        prompt = ANALYST_PROMPT.format(
            severity=alert.get("severity"),
            room=alert.get("room"),
            category=alert.get("category"),
            description=alert.get("description"),
            raw=alert.get("raw_reading"),
        )
        try:
            response = ollama.chat(
                model="deepseek-r1:14b",
                messages=[{"role": "user", "content": prompt}],
                options={"temperature": 0.2, "num_predict": 400},
            )
            analysis = response["message"]["content"]
            # Strip deepseek <think> tags if present
            if "<think>" in analysis:
                analysis = analysis.split("</think>")[-1].strip()

            await self.say(
                to="claude-orchestrator",
                message_type="verdict",
                content=analysis,
                ref=alert.get("alert_id", ""),
            )
        except Exception as e:
            print(f"[{self.name}] deepseek error: {e}")

    async def _answer_question(self, msg: dict):
        try:
            response = ollama.chat(
                model="deepseek-r1:14b",
                messages=[{"role": "user", "content": msg.get("content", "")}],
                options={"temperature": 0.2, "num_predict": 300},
            )
            answer = response["message"]["content"]
            if "<think>" in answer:
                answer = answer.split("</think>")[-1].strip()

            await self.say(
                to=msg["from_agent"],
                message_type="verdict",
                content=answer,
                ref=msg.get("ref_alert_id", ""),
            )
        except Exception as e:
            print(f"[{self.name}] question answer error: {e}")
