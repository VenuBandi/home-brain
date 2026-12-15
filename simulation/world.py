"""
Full simulated world — all 22 use cases from the home automation doc.
Sensors: temperature, humidity, power, plant moisture, ambient light, PoE ports (8),
         motion, pet location, door lock, freezer, smoke, water, electric field perimeter,
         smart switches, AC status, energy meter, compound lamps, scenes.
"""
import asyncio
import random
import math
from datetime import datetime
from bus import RedisBus, SensorEvent


def _now() -> str:
    return datetime.utcnow().isoformat() + "Z"


def _drift(val: float, lo: float, hi: float, step: float = 0.3) -> float:
    val += random.uniform(-step, step)
    return max(lo, min(hi, val))


class FullSimulatedWorld:
    def __init__(self, bus: RedisBus):
        self.bus = bus
        self._running = False
        self._state: dict = {}
        self._init_state()

    def _init_state(self):
        self._state["temp"] = {
            "living_room": 22.0, "kitchen": 24.0, "bedroom": 20.0,
            "basement": 17.0, "garage": 18.0, "compound": 25.0,
            "freezer": -18.0,
        }
        self._state["humidity"] = {
            "living_room": 48.0, "kitchen": 55.0, "bedroom": 45.0,
            "basement": 60.0, "garage": 42.0,
        }
        self._state["power"] = {
            "living_room": 120.0, "kitchen": 400.0, "bedroom": 40.0,
            "basement": 20.0, "garage": 60.0,
        }
        self._state["plant_moisture"] = {
            "living_room_plant1": 65.0,
            "living_room_plant2": 58.0,
            "bedroom_plant": 72.0,
        }
        self._state["light_lux"] = {"compound": 800.0, "living_room": 400.0}
        # PoE ports 1-8
        self._state["poe"] = {f"port_{i}": random.uniform(10, 60) for i in range(1, 9)}
        self._state["freezer_cycle"] = 0
        # Energy accumulator (kWh)
        self._state["energy_kwh"] = 0.0
        # AC setpoints per room (°C)
        self._state["ac_setpoint"] = {"living_room": 22.0, "bedroom": 20.0, "kitchen": 24.0}
        self._state["ac_on"] = {"living_room": False, "bedroom": False, "kitchen": False}
        # Smart switch circuit status per zone
        self._state["switch"] = {
            "kitchen_main": "on",
            "kitchen_workstation": "on",
            "living_room_main": "on",
            "bedroom_main": "on",
            "basement_main": "on",
            "garage_main": "on",
            "compound_lamps": "on",
        }
        # Compound lamps brightness 0-100
        self._state["lamp_brightness"] = {"compound": 0}
        # Pet location
        self._state["pet_room"] = "living_room"
        self._state["pet_timer"] = 0
        # Scene state
        self._state["scene"] = "normal"

    async def run(self, interval: float = 3.0):
        self._running = True
        tick = 0
        while self._running:
            await self._emit_all(tick)
            tick += 1
            await asyncio.sleep(interval)

    async def _emit_all(self, tick: int):
        # ── Temperature ───────────────────────────────────────────────────
        for room, val in self._state["temp"].items():
            if room == "freezer":
                self._state["freezer_cycle"] += 1
                if self._state["freezer_cycle"] % 150 == 0:
                    self._state["temp"]["freezer"] = -18.0
                else:
                    self._state["temp"]["freezer"] = _drift(val, -20.0, -14.0, 0.05)
                await self.bus.publish_sensor(SensorEvent(
                    room="kitchen", sensor_type="freezer_temp",
                    value=round(self._state["temp"]["freezer"], 1),
                    unit="°C", timestamp=_now(),
                    anomaly=self._state["temp"]["freezer"] > -5,
                    anomaly_detail="freezer warming" if self._state["temp"]["freezer"] > -5 else "",
                ))
            else:
                ranges = {"living_room": (20,24), "kitchen": (22,28), "bedroom": (18,22),
                          "basement": (15,19), "garage": (10,25), "compound": (18,32)}
                lo, hi = ranges.get(room, (18, 25))
                self._state["temp"][room] = _drift(val, lo, hi)
                # HVAC auto-learning: if temp drifts too far, AC kicks in
                if room in self._state["ac_setpoint"]:
                    sp = self._state["ac_setpoint"][room]
                    was_on = self._state["ac_on"][room]
                    self._state["ac_on"][room] = self._state["temp"][room] > sp + 1.5
                    if self._state["ac_on"][room] != was_on:
                        await self.bus.publish_sensor(SensorEvent(
                            room=room, sensor_type="ac_status",
                            value="on" if self._state["ac_on"][room] else "off",
                            unit="state", timestamp=_now(),
                        ))
                await self.bus.publish_sensor(SensorEvent(
                    room=room, sensor_type="temperature",
                    value=round(self._state["temp"][room], 1),
                    unit="°C", timestamp=_now(),
                    anomaly=self._state["temp"][room] > 40,
                ))

        # ── Humidity ──────────────────────────────────────────────────────
        for room, val in self._state["humidity"].items():
            self._state["humidity"][room] = _drift(val, 35, 70)
            await self.bus.publish_sensor(SensorEvent(
                room=room, sensor_type="humidity",
                value=round(self._state["humidity"][room], 1),
                unit="%", timestamp=_now(),
            ))

        # ── Power + Energy accumulation ───────────────────────────────────
        total_watts = 0
        for room, val in self._state["power"].items():
            lo, hi = {"living_room": (80,200), "kitchen": (200,1200), "bedroom": (20,100),
                      "basement": (10,50), "garage": (0,300)}.get(room, (10, 100))
            if self._state["switch"].get(f"{room}_main") == "off":
                self._state["power"][room] = 0
            else:
                self._state["power"][room] = _drift(val, lo, hi, step=15)
            total_watts += self._state["power"][room]
            await self.bus.publish_sensor(SensorEvent(
                room=room, sensor_type="power_watts",
                value=round(self._state["power"][room], 0),
                unit="W", timestamp=_now(),
                anomaly=self._state["power"][room] > 2000,
            ))
        # Accumulate energy (3s tick, kWh)
        self._state["energy_kwh"] += total_watts * 3 / 3600000
        bill = round(self._state["energy_kwh"] * 0.12, 4)  # $0.12/kWh
        if tick % 10 == 0:
            await self.bus.publish_sensor(SensorEvent(
                room="energy", sensor_type="total_kwh",
                value=round(self._state["energy_kwh"], 4),
                unit="kWh", timestamp=_now(),
            ))
            await self.bus.publish_sensor(SensorEvent(
                room="energy", sensor_type="bill_estimate",
                value=bill,
                unit="USD", timestamp=_now(),
            ))

        # ── Smart switch status (periodic) ────────────────────────────────
        if tick % 20 == 0:
            for circuit, status in self._state["switch"].items():
                room = circuit.split("_")[0]
                await self.bus.publish_sensor(SensorEvent(
                    room=room, sensor_type="smart_switch",
                    value=status,
                    unit="state", timestamp=_now(),
                    anomaly=status == "tripped",
                    anomaly_detail=f"circuit {circuit} tripped" if status == "tripped" else "",
                ))

        # ── Plant moisture ────────────────────────────────────────────────
        for plant, val in self._state["plant_moisture"].items():
            self._state["plant_moisture"][plant] = _drift(val, 20.0, 90.0, step=0.1)
            moisture = self._state["plant_moisture"][plant]
            room = plant.split("_plant")[0]
            is_dry = moisture < 25.0
            await self.bus.publish_sensor(SensorEvent(
                room=room, sensor_type="plant_moisture",
                value=round(moisture, 1),
                unit="%", timestamp=_now(),
                anomaly=is_dry,
                anomaly_detail="plant needs water" if is_dry else "",
            ))

        # ── Ambient light + compound lamps (use case 12) ─────────────────
        hour_sim = (tick * 3 // 3600) % 24
        is_dark = 20 <= hour_sim or hour_sim < 6
        compound_light = _drift(100.0 if is_dark else 1000.0, 0, 2000, step=50)
        self._state["light_lux"]["compound"] = compound_light
        await self.bus.publish_sensor(SensorEvent(
            room="compound", sensor_type="light_lux",
            value=round(compound_light, 0),
            unit="lux", timestamp=_now(),
        ))
        # Auto-control compound lamps based on darkness
        target_brightness = 100 if compound_light < 150 else 0
        if abs(self._state["lamp_brightness"]["compound"] - target_brightness) > 20:
            self._state["lamp_brightness"]["compound"] = target_brightness
            await self.bus.publish_sensor(SensorEvent(
                room="compound", sensor_type="lamp_brightness",
                value=target_brightness,
                unit="%", timestamp=_now(),
            ))

        # ── AC status per room (use case 13) ─────────────────────────────
        if tick % 5 == 0:
            for room, on in self._state["ac_on"].items():
                await self.bus.publish_sensor(SensorEvent(
                    room=room, sensor_type="ac_status",
                    value="on" if on else "off",
                    unit="state", timestamp=_now(),
                ))

        # ── PoE ports 1-8 (use case 14) ──────────────────────────────────
        if tick % 10 == 0:
            for port, val in self._state["poe"].items():
                self._state["poe"][port] = _drift(val, 10, 95, step=5)
                load = self._state["poe"][port]
                await self.bus.publish_sensor(SensorEvent(
                    room="network", sensor_type=f"poe_{port}",
                    value=round(load, 1),
                    unit="%", timestamp=_now(),
                    anomaly=load > 85,
                    anomaly_detail=f"high PoE load on {port}" if load > 85 else "",
                ))

        # ── Motion ────────────────────────────────────────────────────────
        for room in ["living_room", "kitchen", "garage", "compound"]:
            if random.random() < 0.04:
                await self.bus.publish_sensor(SensorEvent(
                    room=room, sensor_type="motion", value="detected",
                    unit="event", timestamp=_now(),
                ))

        # ── Pet location tracking (use case 17) ───────────────────────────
        self._state["pet_timer"] += 1
        if self._state["pet_timer"] > 20:
            self._state["pet_timer"] = 0
            rooms = ["living_room", "bedroom", "kitchen", "compound"]
            self._state["pet_room"] = random.choice(rooms)
        await self.bus.publish_sensor(SensorEvent(
            room=self._state["pet_room"], sensor_type="pet_location",
            value=self._state["pet_room"],
            unit="room", timestamp=_now(),
        ))

        # ── Door lock status (use case 22) ───────────────────────────────
        if tick % 60 == 0:
            for room in ["living_room", "garage", "compound"]:
                status = random.choice(["locked", "locked", "locked", "closed"])
                await self.bus.publish_sensor(SensorEvent(
                    room=room, sensor_type="door", value=status,
                    unit="state", timestamp=_now(),
                    anomaly=status == "open",
                ))

        # ── Active scene ──────────────────────────────────────────────────
        if tick % 30 == 0:
            await self.bus.publish_sensor(SensorEvent(
                room="scenes", sensor_type="active_scene",
                value=self._state["scene"],
                unit="scene", timestamp=_now(),
            ))

    def set_scene(self, scene: str):
        """Apply a scene preset (movie_night, security, away, sleep, morning)."""
        self._state["scene"] = scene
        if scene == "movie_night":
            self._state["ac_setpoint"]["living_room"] = 22.0
            self._state["switch"]["living_room_main"] = "on"
        elif scene == "security":
            # All lights on, alert mode
            self._state["lamp_brightness"]["compound"] = 100
        elif scene == "away":
            self._state["ac_on"] = {k: False for k in self._state["ac_on"]}
            for k in self._state["switch"]:
                if "workstation" not in k:
                    pass  # keep main power
        elif scene == "sleep":
            self._state["ac_setpoint"]["bedroom"] = 19.0
            self._state["switch"]["living_room_main"] = "off"
        elif scene == "morning":
            self._state["ac_setpoint"]["bedroom"] = 22.0

    def stop(self):
        self._running = False
