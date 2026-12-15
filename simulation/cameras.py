"""
Simulated camera network — one camera per room.
Returns structured scene descriptions based on current room state.
Used by the vision agent in place of real camera frames.
"""
from dataclasses import dataclass
from datetime import datetime
import random

ROOMS = ["living_room", "kitchen", "bedroom", "basement", "garage", "compound"]


@dataclass
class CameraFrame:
    room: str
    timestamp: str
    scene: str              # text description the vision agent reads
    threat_visible: bool
    threat_type: str        # fire | person | animal | none
    severity_estimate: str  # none | low | medium | high | critical
    objects_detected: list[str]
    suggested_action: str


# Normal scenes per room
NORMAL_SCENES = {
    "living_room": [
        "Sofa, coffee table, TV off. No occupants. Lights dim.",
        "Room empty. Ceiling fan spinning. Plants near window look healthy.",
        "One person seated on sofa, using laptop. Everything normal.",
    ],
    "kitchen": [
        "Empty countertops. Stove off. Refrigerator door closed.",
        "One person preparing food. Pots on stove, low flame. No smoke.",
        "Kitchen empty. All appliances off. Lights on.",
    ],
    "bedroom": [
        "Bed made. Curtains drawn. No occupants.",
        "Person sleeping in bed. Night lamp on. All quiet.",
        "Empty room. Window open slightly. Normal.",
    ],
    "basement": [
        "Storage boxes stacked. Water heater visible, no leaks. Lights off.",
        "Basement empty. Pipes visible, dry. No unusual activity.",
        "Laundry area in use. Washer running. No flooding.",
    ],
    "garage": [
        "Car parked inside. Door closed. Tools on wall rack.",
        "Garage empty. Door closed and locked. Normal.",
        "Bike visible. No persons. Lights off.",
    ],
    "compound": [
        "Driveway clear. Gate closed. Exterior lights on.",
        "Garden area visible. No persons. Wind moving trees.",
        "Front gate closed and locked. Street quiet.",
    ],
}

# Scenario-specific scenes
SCENARIO_SCENES = {
    "fire": {
        "kitchen": [
            "ACTIVE FIRE: open flame visible on stovetop, spreading to cabinet above. Heavy smoke. Flame height approx 60cm. No persons visible.",
            "Kitchen engulfed in smoke. Flame source appears to be microwave area. Flame spreading to ceiling tiles. CRITICAL.",
            "Grease fire visible in pan on stove. Flame height 40cm. Smoke filling room. Person visible attempting to flee.",
        ],
        "basement": [
            "Electrical fire near breaker panel. Smoke thick. Flame 30cm, spreading to insulation on pipes.",
            "Boxes near water heater on fire. Flame moderate, 50cm. Dense black smoke. No persons present.",
        ],
        "garage": [
            "Vehicle fire — smoke pouring from engine bay. Flame 80cm. Garage door closed, heat building rapidly.",
        ],
    },
    "intruder": {
        "compound": [
            "ALERT: male figure scaling perimeter wall — dark clothing, face partially covered. No visible weapon. 23:14.",
            "Two figures near gate — crouching, examining lock. No visible weapons. Moving slowly. 02:37.",
            "Unknown person with backpack near compound wall. Attempting to access side gate. 01:22.",
        ],
        "garage": [
            "Person visible inside garage — not matching household profile. Moving toward vehicle. Interior light on.",
            "Unknown individual examining tools rack. Side door appears forced open.",
        ],
    },
    "power": {
        "kitchen": [
            "Sparks visible from outlet near microwave. Slight smoke. No flame yet. Microwave appears dead.",
            "Electrical arc visible at plug board near counter. Smoke smell likely. One outlet blackened.",
        ],
        "basement": [
            "Breaker panel sparking. Small flame at wiring junction. Smoke beginning to build.",
        ],
    },
    "water": {
        "basement": [
            "Water visible pooling on floor near pipe junction. Active drip from overhead pipe. 2cm water depth.",
            "Pipe burst visible. Water spraying from joint. Flooding progressing toward electrical panel.",
        ],
        "kitchen": [
            "Water pooling under sink cabinet. Visible drip from waste pipe. Approximately 1cm depth.",
        ],
    },
}


def _now() -> str:
    return datetime.utcnow().isoformat() + "Z"


class SimulatedCamera:
    def __init__(self):
        self._scenario: dict[str, str] = {}  # room → active scenario

    def set_scenario(self, room: str, scenario: str):
        self._scenario[room] = scenario

    def clear_scenario(self, room: str):
        self._scenario.pop(room, None)

    def capture(self, room: str) -> CameraFrame:
        scenario = self._scenario.get(room)

        if scenario and scenario in SCENARIO_SCENES:
            room_scenes = SCENARIO_SCENES[scenario].get(room)
            if not room_scenes:
                # Try any room for this scenario
                for r, scenes in SCENARIO_SCENES[scenario].items():
                    room_scenes = scenes
                    break

            scene = random.choice(room_scenes)
            threat_map = {
                "fire":     ("fire",    "critical"),
                "intruder": ("person",  "high"),
                "power":    ("fire",    "high"),
                "water":    ("none",    "medium"),
            }
            threat_type, severity = threat_map.get(scenario, ("none", "low"))

            objects = {
                "fire":     ["flame", "smoke", "heat source"],
                "intruder": ["unknown person", "suspicious movement"],
                "power":    ["sparks", "smoke", "electrical arc"],
                "water":    ["water pooling", "pipe damage"],
            }.get(scenario, [])

            action_map = {
                "fire":     "evacuate immediately and call fire dept",
                "intruder": "do not engage — call police",
                "power":    "cut main power and call electrician",
                "water":    "shut water main and call plumber",
            }

            return CameraFrame(
                room=room,
                timestamp=_now(),
                scene=scene,
                threat_visible=True,
                threat_type=threat_type,
                severity_estimate=severity,
                objects_detected=objects,
                suggested_action=action_map.get(scenario, "investigate"),
            )

        # Normal scene
        scenes = NORMAL_SCENES.get(room, ["Camera online. Nothing unusual."])
        return CameraFrame(
            room=room,
            timestamp=_now(),
            scene=random.choice(scenes),
            threat_visible=False,
            threat_type="none",
            severity_estimate="none",
            objects_detected=["normal activity"],
            suggested_action="no action required",
        )
