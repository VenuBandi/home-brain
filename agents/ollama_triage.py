"""
Fast local triage agent using nemotron-mini:latest (2.7GB).
Watches all sensor channels. Detects anomalies and raises alerts.
Runs entirely on-device — no cloud calls, no data leaves the Mac.
"""
import asyncio
import os
import ollama
from agents.base import BaseAgent
from agents.local_policy import enforce_local_inference, local_inference_only
from agents.inference import local_chat
from bus import RedisBus


TRIAGE_PROMPT = """You are a home safety triage agent. A sensor reading just arrived.
Decide: is this normal, suspicious, or dangerous?

Sensor data: {data}
Recent reading in context: value={value}, room={room}, sensor={sensor}

Respond in this exact format:
VERDICT: [NORMAL|SUSPICIOUS|DANGEROUS]
SEVERITY: [LOW|MEDIUM|HIGH|CRITICAL]
CATEGORY: [fire|intruder|power|water|health|normal]
REASON: <one sentence>
ACTION: <what to do next>
"""


def _parse(text: str) -> dict:
    result = {}
    for line in text.strip().splitlines():
        if ":" in line:
            k, _, v = line.partition(":")
            result[k.strip().upper()] = v.strip()
    return result


THRESHOLD_ABOVE = {
    "temperature":  40.0,    # too hot
    "power_watts":  1500.0,  # overload
    "humidity":     85.0,    # flooding/leak
    "poe_load":     85.0,    # network overload
    "freezer_temp": -5.0,    # freezer warming up (value will be negative, so above -5 = bad)
}
THRESHOLD_BELOW = {
    "plant_moisture": 20.0,  # critically dry (<20%)
}

# Only these trigger without a numeric threshold
ANOMALY_SENSORS = {"smoke", "water", "electric_field"}


class OllamaTriage(BaseAgent):
    name = "nemotron-triage"
    watches = [
        "home/kitchen/temperature", "home/basement/temperature",
        "home/garage/temperature",
        "home/kitchen/power_watts", "home/garage/power_watts",
        "home/kitchen/smoke", "home/basement/smoke", "home/garage/smoke",
        "home/basement/water", "home/kitchen/water",
        "home/compound/motion", "home/garage/motion",
        "home/garage/door", "home/compound/door",
        # New sensors from full world
        "home/kitchen/freezer_temp",
        "home/living_room/plant_moisture", "home/bedroom/plant_moisture",
        "home/compound/electric_field",
        "home/network/poe_load",
    ]

    def __init__(self, bus: RedisBus):
        super().__init__(bus)
        self._recent: dict[str, list] = {}

    async def on_event(self, channel: str, data: dict):
        sensor = data.get("sensor_type", "")
        room = data.get("room", "")
        value = data.get("value")
        anomaly_flag = data.get("anomaly", False)

        over  = (sensor in THRESHOLD_ABOVE and isinstance(value, (int, float))
                 and value > THRESHOLD_ABOVE[sensor])
        under = (sensor in THRESHOLD_BELOW and isinstance(value, (int, float))
                 and value < THRESHOLD_BELOW[sensor])
        active_event = sensor in ANOMALY_SENSORS and value in (
            "detected", "trace", "leak_detected", "disturbed", "triggered", True
        )
        should_triage = anomaly_flag or active_event or over or under

        if not should_triage:
            return

        prompt = TRIAGE_PROMPT.format(
            data=data, value=value, room=room, sensor=sensor
        )
        try:
            model = os.getenv("TRIAGE_MODEL", "nemotron-mini:latest")
            enforce_local_inference(model)
            if local_inference_only():
                response=await local_chat(model,[{"role":"user","content":prompt}],150,.1)
            else:
                response = await asyncio.to_thread(
                    ollama.chat,
                    model=model,
                    messages=[{"role": "user", "content": prompt}],
                    options={"temperature": 0.1, "num_predict": 150},
                )
            parsed = _parse(response["message"]["content"])
            verdict = parsed.get("VERDICT", "NORMAL")

            if verdict in ("SUSPICIOUS", "DANGEROUS"):
                severity  = parsed.get("SEVERITY", "MEDIUM")
                category  = parsed.get("CATEGORY", "unknown").lower()
                reason    = parsed.get("REASON", "anomaly detected")
                action    = parsed.get("ACTION", "monitor")

                alert_id = await self.raise_alert(
                    severity=severity,
                    category=category,
                    room=room,
                    description=f"{reason} | Suggested: {action}",
                    raw=data,
                    requires_human=severity in ("HIGH", "CRITICAL"),
                )
                await self.say(
                    to="all",
                    message_type="observation",
                    content=f"[{room}/{sensor}={value}] {reason}. I'm calling this {severity}. {action}",
                    ref=alert_id,
                )
        except Exception as e:
            print(f"[{self.name}] ollama error: {e}")
