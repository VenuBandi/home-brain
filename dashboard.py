"""
Live terminal dashboard.
Terminal 1: python3 main.py --scenario fire
Terminal 2: python3 dashboard.py
"""
import asyncio
import json
import redis.asyncio as aioredis
from datetime import datetime
from rich.console import Console
from rich.table import Table
from rich.panel import Panel
from rich.columns import Columns
from rich.text import Text
from rich.live import Live
from rich.layout import Layout

console = Console()

ROOMS = ["living_room", "kitchen", "bedroom", "basement", "garage", "compound"]

ICONS = {
    "temperature":    "🌡",
    "humidity":       "💧",
    "power_watts":    "⚡",
    "smoke":          "💨",
    "water":          "🚿",
    "motion":         "👁",
    "door":           "🚪",
    "freezer_temp":   "🧊",
    "plant_moisture": "🌱",
    "pet_motion":     "🐾",
    "electric_field": "⚠️",
    "poe_load":       "🌐",
    "light_lux":      "☀️",
}

ALERT_COLORS = {"LOW": "green", "MEDIUM": "yellow", "HIGH": "orange1", "CRITICAL": "red"}


class State:
    def __init__(self):
        self.sensors: dict[str, dict] = {r: {} for r in ROOMS}
        self.alerts:  list[dict] = []
        self.council: list[str]  = []
        self.tick = 0

    def sensor(self, ch: str, d: dict):
        parts = ch.split("/")
        if len(parts) == 3:
            _, room, sensor = parts
            if room in self.sensors:
                self.sensors[room][sensor] = {
                    "value":   d.get("value"),
                    "unit":    d.get("unit", ""),
                    "anomaly": d.get("anomaly", False),
                }
        self.tick += 1

    def alert(self, d: dict):
        self.alerts.insert(0, d)
        self.alerts = self.alerts[:6]

    def council_msg(self, d: dict):
        frm  = d.get("from_agent", "?")
        to   = d.get("to_agent", "all")
        typ  = d.get("message_type", "")
        body = (d.get("content") or d.get("decision") or "")[:100]
        self.council.insert(0, f"[{frm}→{to}] {typ}: {body}")
        self.council = self.council[:10]


def room_panel(room: str, readings: dict) -> Panel:
    tbl = Table(box=None, show_header=False, padding=(0,1))
    tbl.add_column("i", width=3)
    tbl.add_column("s", style="dim", width=16)
    tbl.add_column("v")
    for sensor, info in sorted(readings.items()):
        val  = info.get("value", "—")
        unit = info.get("unit", "")
        anom = info.get("anomaly", False)
        tbl.add_row(
            ICONS.get(sensor, "·"),
            sensor.replace("_"," "),
            Text(f"{val} {unit}".strip(), style="bold red" if anom else "white"),
        )
    if not readings:
        tbl.add_row("·", "waiting...", "")
    has_anom = any(v.get("anomaly") for v in readings.values())
    return Panel(tbl, title=f"[bold]{room.replace('_',' ').upper()}[/bold]",
                 border_style="red" if has_anom else "blue", padding=(0,1))


def alerts_panel(alerts: list) -> Panel:
    t = Text()
    if not alerts:
        t.append("All clear\n", style="dim green")
    for a in alerts:
        sev = a.get("severity","LOW")
        col = ALERT_COLORS.get(sev,"white")
        t.append(f"{sev:8s}", style=f"bold {col}")
        t.append(f" {a.get('category','?').upper():8s} {a.get('room','?')}\n", style="bold")
        t.append(f"  {(a.get('description') or '')[:100]}\n", style="dim")
    return Panel(t, title="[bold red]⚠  ALERTS[/bold red]", border_style="red")


def council_panel(msgs: list) -> Panel:
    t = Text()
    if not msgs:
        t.append("Council quiet\n", style="dim")
    for m in msgs[:8]:
        t.append(m[:140] + "\n", style="dim white")
    return Panel(t, title="[bold yellow]🤖 AGENT COUNCIL[/bold yellow]", border_style="yellow")


def render(state: State) -> Layout:
    layout = Layout()
    layout.split_column(
        Layout(name="header", size=1),
        Layout(name="rooms",  size=26),
        Layout(name="bottom"),
    )
    hdr = Text()
    hdr.append("🏠  HOME BRAIN  ", style="bold white on blue")
    hdr.append(f"  ticks: {state.tick}  alerts: {len(state.alerts)}  ", style="dim")
    hdr.append(datetime.utcnow().strftime("%H:%M:%S UTC"), style="dim")
    layout["header"].update(hdr)

    top_panels = [room_panel(r, state.sensors[r]) for r in ["living_room","kitchen","bedroom"]]
    bot_panels = [room_panel(r, state.sensors[r]) for r in ["basement","garage","compound"]]
    layout["rooms"].split_column(
        Layout(Columns(top_panels, equal=True), size=13),
        Layout(Columns(bot_panels, equal=True), size=13),
    )
    layout["bottom"].split_row(
        Layout(alerts_panel(state.alerts),  ratio=2),
        Layout(council_panel(state.council), ratio=3),
    )
    return layout


async def main():
    state = State()
    r = aioredis.Redis(host="localhost", port=6379, decode_responses=True)
    pubsub = r.pubsub()
    await pubsub.psubscribe("home/*")

    console.print("[bold green]Dashboard ready — waiting for sensor data...[/bold green]")
    console.print("[dim]Run:  python3 main.py --scenario fire   (in another terminal)[/dim]\n")
    await asyncio.sleep(1)

    async def listen():
        async for msg in pubsub.listen():
            if msg["type"] not in ("message","pmessage"):
                continue
            ch = msg.get("channel","")
            try:
                d = json.loads(msg.get("data","{}"))
            except Exception:
                continue
            if "alerts" in ch:
                state.alert(d)
            elif "council" in ch or "decisions" in ch:
                state.council_msg(d)
            else:
                state.sensor(ch, d)

    asyncio.create_task(listen())

    with Live(render(state), refresh_per_second=4, screen=True) as live:
        while True:
            live.update(render(state))
            await asyncio.sleep(0.25)


if __name__ == "__main__":
    asyncio.run(main())
