"""
Simulated Zigbee/Sonoff/Meross/eWeLink sensor network.
Runs realistic baseline readings for all rooms, then injects anomalies on demand.
"""
import asyncio
import random
import math
from datetime import datetime
from bus import RedisBus, SensorEvent


ROOMS = ["living_room", "kitchen", "bedroom", "basement", "garage", "compound"]

# Baseline ranges per sensor type per room
BASELINES = {
    "temperature": {
        "living_room": (20.0, 24.0),
        "kitchen":     (22.0, 28.0),
        "bedroom":     (18.0, 22.0),
        "basement":    (15.0, 19.0),
        "garage":      (10.0, 25.0),
        "compound":    (18.0, 32.0),
    },
    "humidity": {
        "living_room": (40.0, 55.0),
        "kitchen":     (45.0, 65.0),
        "bedroom":     (38.0, 52.0),
        "basement":    (50.0, 70.0),
        "garage":      (35.0, 55.0),
        "compound":    (40.0, 80.0),
    },
    "power_watts": {
        "living_room": (80.0,  200.0),
        "kitchen":     (200.0, 1200.0),
        "bedroom":     (20.0,  100.0),
        "basement":    (10.0,  50.0),
        "garage":      (0.0,   300.0),
        "compound":    (5.0,   30.0),
    },
}

MOTION_ROOMS   = ["living_room", "kitchen", "garage", "compound"]
DOOR_ROOMS     = ["living_room", "garage", "compound"]
WATER_ROOMS    = ["kitchen", "basement"]
SMOKE_ROOMS    = ["kitchen", "basement", "garage"]


def _now() -> str:
    return datetime.utcnow().isoformat() + "Z"


def _drift(val: float, lo: float, hi: float, step: float = 0.3) -> float:
    val += random.uniform(-step, step)
    return max(lo, min(hi, val))


class SimulatedSensorNetwork:
    def __init__(self, bus: RedisBus):
        self.bus = bus
        self._state: dict[str, dict[str, float]] = {}
        self._running = False

        for sensor, rooms in BASELINES.items():
            self._state[sensor] = {}
            for room, (lo, hi) in rooms.items():
                self._state[sensor][room] = random.uniform(lo, hi)

    async def run_baseline(self, interval: float = 2.0):
        """Continuously publish normal sensor readings."""
        self._running = True
        tick = 0
        while self._running:
            for room in ROOMS:
                await self._emit_room(room, tick)
            tick += 1
            await asyncio.sleep(interval)

    async def _emit_room(self, room: str, tick: int):
        for sensor, rooms in BASELINES.items():
            if room not in rooms:
                continue
            lo, hi = rooms[room]
            self._state[sensor][room] = _drift(self._state[sensor][room], lo, hi)
            val = round(self._state[sensor][room], 2)
            unit = {"temperature": "°C", "humidity": "%", "power_watts": "W"}[sensor]
            await self.bus.publish_sensor(SensorEvent(
                room=room, sensor_type=sensor, value=val,
                unit=unit, timestamp=_now()
            ))

        # Motion: random low-probability pulse
        if room in MOTION_ROOMS and random.random() < 0.05:
            await self.bus.publish_sensor(SensorEvent(
                room=room, sensor_type="motion", value="detected",
                unit="event", timestamp=_now()
            ))

        # Door: rarely changes
        if room in DOOR_ROOMS and tick % 150 == 0:
            status = random.choice(["open", "closed", "locked"])
            await self.bus.publish_sensor(SensorEvent(
                room=room, sensor_type="door", value=status,
                unit="state", timestamp=_now()
            ))

    def stop(self):
        self._running = False


# --- Anomaly scenarios (called by scenarios.py) ---

async def inject_fire(network: SimulatedSensorNetwork, room: str = "kitchen"):
    """Ramp temperature + smoke in room to simulate fire."""
    print(f"[sim] INJECTING FIRE in {room}")
    for temp in [45, 65, 90, 130, 180]:
        await network.bus.publish_sensor(SensorEvent(
            room=room, sensor_type="temperature", value=float(temp),
            unit="°C", timestamp=_now(), anomaly=True,
            anomaly_detail=f"rapid temperature rise: {temp}°C"
        ))
        await network.bus.publish_sensor(SensorEvent(
            room=room, sensor_type="smoke", value="detected",
            unit="event", timestamp=_now(), anomaly=True,
            anomaly_detail="smoke particles above threshold"
        ))
        await asyncio.sleep(0.8)


async def inject_intruder(network: SimulatedSensorNetwork, room: str = "compound"):
    """Simulate perimeter breach with repeated motion + door open."""
    print(f"[sim] INJECTING INTRUDER at {room}")
    for _ in range(4):
        await network.bus.publish_sensor(SensorEvent(
            room=room, sensor_type="motion", value="detected",
            unit="event", timestamp=_now(), anomaly=True,
            anomaly_detail="repeated motion — possible intruder"
        ))
        await asyncio.sleep(0.5)
    await network.bus.publish_sensor(SensorEvent(
        room="garage", sensor_type="door", value="open",
        unit="state", timestamp=_now(), anomaly=True,
        anomaly_detail="garage door opened — no schedule match"
    ))


async def inject_power_overload(network: SimulatedSensorNetwork, room: str = "kitchen"):
    """Spike power draw to simulate overload / microwave trip."""
    print(f"[sim] INJECTING POWER OVERLOAD in {room}")
    for watts in [1800, 2400, 3200, 0]:
        await network.bus.publish_sensor(SensorEvent(
            room=room, sensor_type="power_watts", value=float(watts),
            unit="W", timestamp=_now(), anomaly=watts > 2000,
            anomaly_detail=f"{'circuit overload' if watts > 2000 else 'circuit tripped'}"
        ))
        await asyncio.sleep(0.6)


async def inject_water_leak(network: SimulatedSensorNetwork, room: str = "basement"):
    print(f"[sim] INJECTING WATER LEAK in {room}")
    await network.bus.publish_sensor(SensorEvent(
        room=room, sensor_type="water", value="leak_detected",
        unit="event", timestamp=_now(), anomaly=True,
        anomaly_detail="water sensor triggered — possible pipe leak"
    ))
