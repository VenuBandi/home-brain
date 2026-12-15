"""
Full scenario injections for the simulated world.
Each scenario ramps sensors realistically, then holds the anomaly state.
"""
import asyncio
from datetime import datetime
import random
from bus import RedisBus, SensorEvent
from simulation.cameras import SimulatedCamera


def _now() -> str:
    return datetime.utcnow().isoformat() + "Z"


async def scenario_fire(bus: RedisBus, camera: SimulatedCamera, room: str = "kitchen"):
    print(f"\n🔥 SCENARIO: FIRE in {room}\n")
    camera.set_scenario(room, "fire")

    # Ramp temperature rapidly
    for temp in [38, 55, 75, 100, 145, 190]:
        await bus.publish_sensor(SensorEvent(
            room=room, sensor_type="temperature", value=float(temp),
            unit="°C", timestamp=_now(), anomaly=temp > 40,
            anomaly_detail=f"rapid temperature rise: {temp}°C",
        ))
        await bus.publish_sensor(SensorEvent(
            room=room, sensor_type="smoke", value="detected",
            unit="event", timestamp=_now(), anomaly=True,
            anomaly_detail="smoke particles above threshold",
        ))
        await asyncio.sleep(0.7)

    # Power spike (oven/microwave overload)
    await bus.publish_sensor(SensorEvent(
        room=room, sensor_type="power_watts", value=3800.0,
        unit="W", timestamp=_now(), anomaly=True,
        anomaly_detail="power spike during fire event",
    ))


async def scenario_intruder(bus: RedisBus, camera: SimulatedCamera):
    print(f"\n🚨 SCENARIO: INTRUDER at compound/garage\n")
    camera.set_scenario("compound", "intruder")
    camera.set_scenario("garage", "intruder")

    # Compound wall electric field disturbance
    await bus.publish_sensor(SensorEvent(
        room="compound", sensor_type="electric_field", value="disturbed",
        unit="event", timestamp=_now(), anomaly=True,
        anomaly_detail="perimeter wall electric field disturbance — possible intrusion",
    ))
    await asyncio.sleep(0.5)

    # Repeated motion
    for _ in range(5):
        await bus.publish_sensor(SensorEvent(
            room="compound", sensor_type="motion", value="detected",
            unit="event", timestamp=_now(), anomaly=True,
            anomaly_detail="repeated motion — not matching any household schedule",
        ))
        await asyncio.sleep(0.4)

    # Garage door opened without schedule
    await bus.publish_sensor(SensorEvent(
        room="garage", sensor_type="door", value="open",
        unit="state", timestamp=_now(), anomaly=True,
        anomaly_detail="garage door opened — no schedule match, 02:14",
    ))

    # Motion inside garage
    await bus.publish_sensor(SensorEvent(
        room="garage", sensor_type="motion", value="detected",
        unit="event", timestamp=_now(), anomaly=True,
        anomaly_detail="motion inside garage after unscheduled door open",
    ))


async def scenario_power_overload(bus: RedisBus, camera: SimulatedCamera, room: str = "kitchen"):
    print(f"\n⚡ SCENARIO: POWER OVERLOAD in {room}\n")
    camera.set_scenario(room, "power")

    for watts in [1800, 2400, 3200, 4100]:
        await bus.publish_sensor(SensorEvent(
            room=room, sensor_type="power_watts", value=float(watts),
            unit="W", timestamp=_now(), anomaly=watts > 2000,
            anomaly_detail=f"overload: {watts}W on circuit",
        ))
        await asyncio.sleep(0.5)

    # Circuit trip
    await asyncio.sleep(0.5)
    await bus.publish_sensor(SensorEvent(
        room=room, sensor_type="power_watts", value=0.0,
        unit="W", timestamp=_now(), anomaly=True,
        anomaly_detail="circuit tripped — total power loss in zone",
    ))

    # Sparks detected
    await bus.publish_sensor(SensorEvent(
        room=room, sensor_type="smoke", value="trace",
        unit="event", timestamp=_now(), anomaly=True,
        anomaly_detail="electrical burn smell / micro-arcing near plug board",
    ))


async def scenario_water_leak(bus: RedisBus, camera: SimulatedCamera, room: str = "basement"):
    print(f"\n💧 SCENARIO: WATER LEAK in {room}\n")
    camera.set_scenario(room, "water")

    await bus.publish_sensor(SensorEvent(
        room=room, sensor_type="water", value="leak_detected",
        unit="event", timestamp=_now(), anomaly=True,
        anomaly_detail="water sensor triggered — moisture at floor level",
    ))
    await asyncio.sleep(0.8)

    # Humidity spike (leak saturating air)
    for humidity in [72, 80, 88, 94]:
        await bus.publish_sensor(SensorEvent(
            room=room, sensor_type="humidity", value=float(humidity),
            unit="%", timestamp=_now(), anomaly=humidity > 80,
            anomaly_detail=f"humidity spike: {humidity}% — active water ingress",
        ))
        await asyncio.sleep(0.5)

    # Temperature drop (cold water pipe burst)
    await bus.publish_sensor(SensorEvent(
        room=room, sensor_type="temperature", value=10.5,
        unit="°C", timestamp=_now(), anomaly=True,
        anomaly_detail="temperature drop — cold water from pipe burst",
    ))


async def scenario_plant_alert(bus: RedisBus):
    print(f"\n🌱 SCENARIO: PLANTS NEED WATER\n")
    for plant in ["living_room_plant1", "living_room_plant2", "bedroom_plant"]:
        room = plant.split("_plant")[0]
        await bus.publish_sensor(SensorEvent(
            room=room, sensor_type="plant_moisture", value=15.0,
            unit="%", timestamp=_now(), anomaly=True,
            anomaly_detail=f"{plant} critically dry — needs water immediately",
        ))
        await asyncio.sleep(0.3)


async def scenario_freezer_temp(bus: RedisBus):
    print(f"\n🧊 SCENARIO: FREEZER TEMPERATURE RISING\n")
    for temp in [-10, -5, 0, 4, 8]:
        await bus.publish_sensor(SensorEvent(
            room="kitchen", sensor_type="freezer_temp", value=float(temp),
            unit="°C", timestamp=_now(), anomaly=temp > -5,
            anomaly_detail=f"freezer temperature rising: {temp}°C — compressor may have failed",
        ))
        await asyncio.sleep(0.6)
    # Auto-cutoff: smart switch trips when temp > -5
    await bus.publish_sensor(SensorEvent(
        room="kitchen", sensor_type="smart_switch", value="tripped",
        unit="state", timestamp=_now(), anomaly=True,
        anomaly_detail="freezer smart switch cut — temp threshold exceeded, protecting compressor",
    ))


async def scenario_scene(bus: RedisBus, scene: str):
    labels = {
        "movie_night": "🎬 SCENE: MOVIE NIGHT",
        "security":    "🔒 SCENE: SECURITY MODE",
        "away":        "🏃 SCENE: AWAY MODE",
        "sleep":       "🌙 SCENE: SLEEP MODE",
        "morning":     "☀️  SCENE: MORNING ROUTINE",
    }
    print(f"\n{labels.get(scene, scene.upper())}\n")
    await bus.publish_sensor(SensorEvent(
        room="scenes", sensor_type="active_scene", value=scene,
        unit="scene", timestamp=_now(),
    ))
    # Scene-specific side effects
    if scene == "movie_night":
        await bus.publish_sensor(SensorEvent(
            room="living_room", sensor_type="lamp_brightness", value=20,
            unit="%", timestamp=_now(),
        ))
        await bus.publish_sensor(SensorEvent(
            room="living_room", sensor_type="ac_status", value="on",
            unit="state", timestamp=_now(),
        ))
    elif scene == "security":
        await bus.publish_sensor(SensorEvent(
            room="compound", sensor_type="lamp_brightness", value=100,
            unit="%", timestamp=_now(),
        ))
        for door in ["living_room", "garage", "compound"]:
            await bus.publish_sensor(SensorEvent(
                room=door, sensor_type="door", value="locked",
                unit="state", timestamp=_now(),
            ))
    elif scene == "away":
        for room in ["living_room", "kitchen", "bedroom", "basement", "garage"]:
            await bus.publish_sensor(SensorEvent(
                room=room, sensor_type="ac_status", value="off",
                unit="state", timestamp=_now(),
            ))
    elif scene == "sleep":
        await bus.publish_sensor(SensorEvent(
            room="bedroom", sensor_type="ac_status", value="on",
            unit="state", timestamp=_now(),
        ))
        await bus.publish_sensor(SensorEvent(
            room="living_room", sensor_type="lamp_brightness", value=0,
            unit="%", timestamp=_now(),
        ))
    elif scene == "morning":
        for room in ["living_room", "kitchen", "bedroom"]:
            await bus.publish_sensor(SensorEvent(
                room=room, sensor_type="lamp_brightness", value=80,
                unit="%", timestamp=_now(),
            ))


async def scenario_poe_overload(bus: RedisBus):
    """Simulate PoE port overload — identify problem port (use case 14)."""
    print(f"\n📡 SCENARIO: PoE PORT OVERLOAD\n")
    for port in range(1, 9):
        load = 95 if port == 4 else random.randint(20, 60)
        await bus.publish_sensor(SensorEvent(
            room="network", sensor_type=f"poe_port_{port}",
            value=float(load),
            unit="%", timestamp=_now(),
            anomaly=load > 85,
            anomaly_detail=f"PoE port {port} critically overloaded — causing router instability" if load > 85 else "",
        ))
    await asyncio.sleep(0.5)
    # Network-wide poe_load summary
    await bus.publish_sensor(SensorEvent(
        room="network", sensor_type="poe_load", value=94.0,
        unit="%", timestamp=_now(), anomaly=True,
        anomaly_detail="PoE port 4 overloaded — recommend dedicated PoE line for that device",
    ))
