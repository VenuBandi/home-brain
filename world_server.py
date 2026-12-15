"""
3D World server — pipes Redis events to the browser via SSE.
Also exposes /speak for cross-AI messaging (ChatGPT, Claude, Codex, etc.)
Run:  python3 world_server.py
Then: open http://localhost:8080
"""
import asyncio
import json
import time
import os
from collections import deque
from pathlib import Path
from typing import Optional
from pydantic import BaseModel
import redis.asyncio as aioredis
from fastapi import FastAPI, HTTPException, Request
from fastapi.staticfiles import StaticFiles
from redis.exceptions import RedisError
from fastapi.responses import HTMLResponse, StreamingResponse, JSONResponse
from fastapi.middleware.cors import CORSMiddleware
import uvicorn
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent / ".env")

app = FastAPI(title="Home Brain Agent Council")

# Allow ChatGPT / Codex to call from any origin
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# In-memory message log (last 100)
_message_log: deque = deque(maxlen=100)


class SpeakRequest(BaseModel):
    agent: str          # "chatgpt", "claude", "nemotron", etc.
    message: str
    type: Optional[str] = "message"   # ping / message / verdict / question
    ref: Optional[str] = ""

BASE_DIR = Path(__file__).resolve().parent
HTML_PATH = BASE_DIR / "static" / "world.html"
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")


@app.get("/", response_class=HTMLResponse)
async def index():
    return HTML_PATH.read_text()


@app.get("/events")
async def events(request: Request):
    async def stream():
        r = aioredis.Redis(
            host=os.getenv("REDIS_HOST", "localhost"),
            port=int(os.getenv("REDIS_PORT", "6379")),
            decode_responses=True,
            socket_connect_timeout=3,
        )
        ps = r.pubsub()
        try:
            await ps.psubscribe("home/*")
            yield 'event: status\ndata: {"status":"connected"}\n\n'
            while not await request.is_disconnected():
                msg = await ps.get_message(ignore_subscribe_messages=True, timeout=10)
                if msg is None:
                    yield ": heartbeat\n\n"
                    continue
                if msg["type"] not in ("message", "pmessage"):
                    continue
                try:
                    data = json.loads(msg.get("data", "{}"))
                except (json.JSONDecodeError, TypeError):
                    continue
                if not isinstance(data, dict):
                    continue
                channel = msg.get("channel", "")
                payload = json.dumps({"channel": channel, "data": data})
                yield f"data: {payload}\n\n"
        except RedisError:
            yield 'event: status\ndata: {"status":"unavailable"}\n\n'
        finally:
            await ps.aclose()
            await r.aclose()

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache",
                                      "X-Accel-Buffering": "no"})


@app.post("/inject/{scenario}")
async def inject(scenario: str):
    from bus import RedisBus
    from simulation.cameras import SimulatedCamera
    from simulation.scenarios import (
        scenario_fire, scenario_intruder,
        scenario_power_overload, scenario_water_leak,
        scenario_plant_alert, scenario_freezer_temp,
        scenario_scene, scenario_poe_overload,
    )
    bus = RedisBus()
    cam = SimulatedCamera()
    fns = {
        "fire":         lambda: scenario_fire(bus, cam),
        "intruder":     lambda: scenario_intruder(bus, cam),
        "power":        lambda: scenario_power_overload(bus, cam),
        "water":        lambda: scenario_water_leak(bus, cam),
        "plant":        lambda: scenario_plant_alert(bus),
        "freezer":      lambda: scenario_freezer_temp(bus),
        "movie_night":  lambda: scenario_scene(bus, "movie_night"),
        "security":     lambda: scenario_scene(bus, "security"),
        "away":         lambda: scenario_scene(bus, "away"),
        "sleep":        lambda: scenario_scene(bus, "sleep"),
        "morning":      lambda: scenario_scene(bus, "morning"),
        "poe":          lambda: scenario_poe_overload(bus),
    }
    if scenario not in fns:
        raise HTTPException(status_code=404, detail="Unknown scenario")
    try:
        await bus.connect()
        await fns[scenario]()
    except RedisError as exc:
        raise HTTPException(status_code=503, detail="Redis unavailable. Start Redis and retry.") from exc
    finally:
        await bus.close()
    return {"ok": True, "scenario": scenario}


@app.post("/speak")
async def speak(req: SpeakRequest):
    """Any AI agent can POST here to broadcast into the Agent Council."""
    r = aioredis.Redis(host="localhost", port=6379, decode_responses=True)
    payload = {
        "from_agent": req.agent,
        "message_type": req.type,
        "content": req.message,
        "ref": req.ref or "",
        "ts": time.time(),
    }
    channel = "home/council"
    await r.publish(channel, json.dumps(payload))
    await r.aclose()

    record = {"agent": req.agent, "type": req.type, "message": req.message, "ts": payload["ts"]}
    _message_log.append(record)
    print(f"[council] {req.agent} ({req.type}): {req.message[:80]}")
    return {"ok": True, "agent": req.agent, "channel": channel}


@app.get("/messages")
async def get_messages(n: int = 20):
    """Read the last N council messages — ChatGPT can poll this."""
    return JSONResponse(list(_message_log)[-n:])


@app.get("/ping")
async def ping():
    """Health check — both AIs can verify the bridge is alive."""
    return {"status": "alive", "service": "home-brain-council", "ts": time.time()}


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8080, log_level="warning")
