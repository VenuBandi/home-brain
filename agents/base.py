"""Base agent class. All agents inherit this."""
import asyncio
from abc import ABC, abstractmethod
from bus import RedisBus, AlertEvent, CouncilMessage, CH_ALERT, CH_COUNCIL
from datetime import datetime


def _now() -> str:
    return datetime.utcnow().isoformat() + "Z"


class BaseAgent(ABC):
    name: str
    watches: list[str]   # Redis channels this agent subscribes to

    def __init__(self, bus: RedisBus):
        self.bus = bus

    async def start(self):
        await self.bus.subscribe(self.watches, self._dispatch)

    async def _dispatch(self, channel: str, data: dict):
        await self.on_event(channel, data)

    @abstractmethod
    async def on_event(self, channel: str, data: dict):
        ...

    async def raise_alert(self, severity: str, category: str, room: str,
                          description: str, raw: dict, requires_human: bool = True) -> str:
        event = AlertEvent(
            source_agent=self.name,
            severity=severity,
            category=category,
            room=room,
            description=description,
            raw_reading=raw,
            timestamp=_now(),
            requires_human=requires_human,
        )
        alert_id = await self.bus.publish_alert(event)
        print(f"[{self.name}] ALERT {severity} — {description}")
        return alert_id

    async def say(self, to: str, message_type: str, content: str, ref: str = ""):
        msg = CouncilMessage(
            from_agent=self.name,
            to_agent=to,
            message_type=message_type,
            content=content,
            timestamp=_now(),
            ref_alert_id=ref,
        )
        await self.bus.publish_council(msg)
        print(f"[{self.name}→{to}] {message_type}: {content[:100]}")
