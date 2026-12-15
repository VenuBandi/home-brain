"""
Redis pub/sub event bus. Agents publish sensor events; other agents subscribe.
Channel naming: home/<room>/<sensor_type>
e.g. home/kitchen/temperature, home/perimeter/motion, home/all/alert
"""
import json
import asyncio
import redis.asyncio as aioredis
from dataclasses import dataclass, asdict
from typing import Callable, Awaitable
from datetime import datetime
import os

REDIS_HOST = os.getenv("REDIS_HOST", "localhost")
REDIS_PORT = int(os.getenv("REDIS_PORT", 6379))

# Well-known channels
CH_SENSOR     = "home/{room}/{sensor}"   # raw sensor data
CH_ALERT      = "home/alerts"            # any agent posts threats here
CH_DECISION   = "home/decisions"         # orchestrator posts final decisions
CH_COUNCIL    = "home/council"           # agent-to-agent deliberation


@dataclass
class SensorEvent:
    room: str
    sensor_type: str    # temperature | power | motion | door | water | smoke
    value: float | str
    unit: str
    timestamp: str
    anomaly: bool = False
    anomaly_detail: str = ""

    def channel(self) -> str:
        return f"home/{self.room}/{self.sensor_type}"


@dataclass
class AlertEvent:
    source_agent: str
    severity: str           # LOW | MEDIUM | HIGH | CRITICAL
    category: str           # fire | intruder | power | water | health
    room: str
    description: str
    raw_reading: dict
    timestamp: str
    requires_human: bool = True


@dataclass
class CouncilMessage:
    from_agent: str
    to_agent: str           # "all" for broadcast
    message_type: str       # observation | question | verdict | action
    content: str
    timestamp: str
    ref_alert_id: str = ""


def _now() -> str:
    return datetime.utcnow().isoformat() + "Z"


class RedisBus:
    def __init__(self):
        self._redis = None

    async def connect(self):
        self._redis = await aioredis.from_url(
            f"redis://{REDIS_HOST}:{REDIS_PORT}",
            decode_responses=True
        )

    async def publish(self, channel: str, data: dict):
        payload = json.dumps({**data, "_ts": _now()})
        await self._redis.publish(channel, payload)

    async def publish_sensor(self, event: SensorEvent):
        await self.publish(event.channel(), asdict(event))

    async def publish_alert(self, event: AlertEvent):
        alert_dict = asdict(event)
        alert_id = f"alert:{event.room}:{event.category}:{_now()}"
        await self._redis.set(alert_id, json.dumps(alert_dict), ex=3600)
        await self.publish(CH_ALERT, {**alert_dict, "alert_id": alert_id})
        return alert_id

    async def publish_council(self, msg: CouncilMessage):
        await self.publish(CH_COUNCIL, asdict(msg))

    async def subscribe(
        self,
        channels: list[str],
        handler: Callable[[str, dict], Awaitable[None]]
    ):
        pubsub = self._redis.pubsub()
        patterns = [channel for channel in channels if any(c in channel for c in "*?[")]
        exact = [channel for channel in channels if channel not in patterns]
        try:
            if exact:
                await pubsub.subscribe(*exact)
            if patterns:
                await pubsub.psubscribe(*patterns)
            async for message in pubsub.listen():
                if message["type"] in ("message", "pmessage"):
                    try:
                        data = json.loads(message["data"])
                        await handler(message["channel"], data)
                    except Exception as e:
                        print(f"[bus] handler error on {message['channel']}: {e}")
        finally:
            await pubsub.aclose()

    async def close(self):
        if self._redis:
            await self._redis.aclose()
