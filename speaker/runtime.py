"""Durable command execution with explicit demo and Home Assistant adapters."""
import asyncio
import hashlib
import json
import os
import sqlite3
import time
import uuid
from pathlib import Path

import httpx
from pydantic import ValidationError

from speaker.intents import plan_command
from speaker.schema import Action, Settings


class Store:
    def __init__(self, path: str):
        path = Path(path).expanduser()
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("CREATE TABLE IF NOT EXISTS commands (id TEXT PRIMARY KEY, digest TEXT, result TEXT)")
        self.db.execute("CREATE TABLE IF NOT EXISTS devices (id TEXT PRIMARY KEY, value TEXT)")
        self.db.commit()

    def reserve(self, request_id: str, digest: str):
        row = self.db.execute("SELECT digest,result FROM commands WHERE id=?", (request_id,)).fetchone()
        if row:
            if row[0] != digest:
                raise ValueError("Request ID was already used for a different command/configuration")
            if row[1] is None:
                raise ValueError("Previous execution is incomplete; inspect device state before retrying with a new ID")
            return json.loads(row[1])
        self.db.execute("INSERT INTO commands VALUES (?,?,NULL)", (request_id, digest))
        self.db.commit()  # Reserve BEFORE touching a device; a crash never silently retries an action.

    def finish(self, request_id: str, result: dict):
        self.db.execute("UPDATE commands SET result=? WHERE id=?", (json.dumps(result),request_id))
        self.db.commit()

    def get_state(self, target: str):
        row = self.db.execute("SELECT value FROM devices WHERE id=?", (target,)).fetchone()
        return json.loads(row[0]) if row else {"state": "off", "brightness": 0, "temperature": 22}

    def set_state(self, target: str, value: dict):
        self.db.execute("INSERT OR REPLACE INTO devices VALUES (?,?)", (target,json.dumps(value)))
        self.db.commit()

    def close(self):
        self.db.close()


class DemoAdapter:
    source = "simulated"

    def __init__(self, store: Store):
        self.store = store

    async def read(self, target: str):
        return self.store.get_state(target)

    async def execute(self, action: Action):
        state = self.store.get_state(action.target)
        if action.operation in {"on", "off"}:
            state["state"] = action.operation
        elif action.operation == "brightness":
            state.update(brightness=action.value, state="on" if action.value else "off")
        elif action.operation == "temperature":
            state["temperature"] = action.value
        self.store.set_state(action.target,state)
        return state, True


class HomeAssistantAdapter:
    source = "home_assistant_reported"

    def __init__(self, config: Settings, client: httpx.AsyncClient, token: str):
        if not token:
            raise ValueError("Set HOME_ASSISTANT_TOKEN before using home_assistant mode")
        self.config, self.client = config, client
        self.headers = {"Authorization": "Bearer " + token}
        self.temperature_unit = None

    async def read(self, target: str):
        device = self.config.devices[target]
        response = await self.client.get(self.config.home_assistant_url + "/api/states/" + device.entity_id, headers=self.headers)
        response.raise_for_status()
        value = response.json()
        if value.get("state") in {"unknown", "unavailable", None}:
            raise ValueError("Device is unavailable in Home Assistant")
        attrs = value.get("attributes", {})
        unit=attrs.get("temperature_unit")
        if device.domain=="climate" and unit is None:
            # HA normally stores its unit system in /api/config, not on each climate state.
            if self.temperature_unit is None:
                system=await self.client.get(self.config.home_assistant_url+"/api/config",headers=self.headers)
                system.raise_for_status()
                self.temperature_unit=system.json().get("unit_system",{}).get("temperature")
            unit=self.temperature_unit
        return {"state": value["state"], "brightness": (attrs.get("brightness") or 0)*100/255,
                "temperature": attrs.get("temperature"), "temperature_unit": unit,
                "hvac_modes": attrs.get("hvac_modes",[])}

    @staticmethod
    def matches(action: Action, state: dict):
        if action.operation == "brightness":
            return state["state"] == ("on" if action.value else "off") and (not action.value or abs(state["brightness"]-action.value)<=2)
        if action.operation == "temperature":
            return state.get("temperature") is not None and abs(state["temperature"]-action.value)<0.1
        return state["state"] == action.operation or (action.operation == "on" and state["state"] in {"cool","heat","auto","heat_cool","fan_only","dry"})

    async def execute(self, action: Action):
        device = self.config.devices[action.target]
        before = await self.read(action.target)
        data = {"entity_id": device.entity_id}
        service = "turn_" + action.operation
        if action.operation == "brightness":
            service = "turn_on" if action.value else "turn_off"
            if action.value:
                data["brightness_pct"] = action.value
        elif action.operation == "temperature":
            if before.get("temperature_unit") not in {"°C", "C", "celsius"}:
                raise ValueError("This prototype requires a thermostat configured in Celsius")
            service, data["temperature"] = "set_temperature", action.value
        elif device.domain == "climate":
            # Do not guess a thermostat operating mode when turning it on.
            if action.operation == "on":
                raise ValueError("Use a configured temperature command; climate on requires an explicit HVAC-mode integration")
            service, data["hvac_mode"] = "set_hvac_mode", "off"
        response = await self.client.post(self.config.home_assistant_url + f"/api/services/{device.domain}/{service}",
                                          headers=self.headers,json=data)
        response.raise_for_status()
        deadline = time.monotonic()+self.config.confirmation_seconds
        while True:
            state = await self.read(action.target)
            if self.matches(action,state):
                return state, True
            if time.monotonic()>=deadline:
                return state, False
            await asyncio.sleep(min(.15, max(0,deadline-time.monotonic())))


class SpeakerEngine:
    def __init__(self, config: Settings, client: httpx.AsyncClient | None = None, adapter=None):
        self.config = config
        if adapter is None and config.mode=="home_assistant" and not os.getenv("HOME_ASSISTANT_TOKEN"):
            raise ValueError("Set HOME_ASSISTANT_TOKEN before using home_assistant mode")
        self.store = Store(config.state_path)
        self.client = client or httpx.AsyncClient(timeout=30,trust_env=False,follow_redirects=False)
        self.owns_client = client is None
        self.lock = asyncio.Lock()
        self.adapter = adapter or (DemoAdapter(self.store) if config.mode == "demo" else
                                   HomeAssistantAdapter(config,self.client,os.getenv("HOME_ASSISTANT_TOKEN","")))

    async def close(self):
        if self.owns_client:
            await self.client.aclose()
        self.store.close()

    async def handle(self, text: str, request_id: str | None = None):
        if not 1 <= len(text.strip()) <= 1000:
            raise ValueError("Command must contain 1 to 1000 characters")
        request_id = request_id or str(uuid.uuid4())
        if not 1 <= len(request_id)<=100:
            raise ValueError("Invalid request ID")
        digest = hashlib.sha256((text + self.config.model_dump_json()).encode()).hexdigest()
        async with self.lock:
            cached = self.store.reserve(request_id,digest)
            if cached:
                return {**cached, "replayed": True}
            result = {"request_id":request_id,"mode":self.config.mode,"source":self.adapter.source,
                      "status":"failed","steps":[],"replayed":False}
            try:
                plan, proposed = await plan_command(text,self.config,self.client)
                # Validate the WHOLE plan before the first side effect.
                self.config.validate_plan(plan)
                if proposed:
                    result.update(status="proposed",proposed_actions=plan.model_dump()["actions"],
                        reply="I prepared a local model suggestion. Review it and issue the exact device or scene command to execute it.")
                    if self.config.mode=="demo":
                        result["reply"]="Simulation. "+result["reply"]
                    self.store.finish(request_id,result)
                    return result
                for action in plan.actions:
                    if action.operation == "status":
                        state,confirmed = await self.adapter.read(action.target), True
                    else:
                        state,confirmed = await self.adapter.execute(action)
                    result["steps"].append({**action.model_dump(),"state":state,"confirmed":confirmed})
                    if not confirmed:
                        result["status"]="unconfirmed"
                        result["reply"]="I sent the command, but the requested device state has not been confirmed."
                        break
                else:
                    result["status"]="completed"
                    answers=[]
                    for step in result["steps"]:
                        name=self.config.devices[step["target"]].name
                        state=step["state"]
                        if step["operation"] == "status":
                            answers.append(f"{name} is {state['state']}")
                        elif step["operation"] == "brightness":
                            answers.append(f"{name} brightness is {step['value']:g} percent")
                        elif step["operation"] == "temperature":
                            answers.append(f"{name} setpoint is {step['value']:g} degrees Celsius")
                        else:
                            answers.append(f"{name} is {step['operation']}")
                    result["reply"]=". ".join(answers)+"."
            except (ValueError,KeyError,httpx.HTTPError) as exc:
                result["status"]="partial" if result["steps"] else "failed"
                # Keep HTTP details and credentials out of spoken responses/logs.
                result["reply"]=("The proposed command failed validation; check the configured device names and limits."
                    if isinstance(exc,ValidationError) else str(exc) if isinstance(exc,ValueError)
                    else "A local service or device could not complete the request.")
            except asyncio.CancelledError:
                result.update(status="interrupted",reply="Execution was interrupted. Check device state before issuing another command.")
                self.store.finish(request_id,result)
                raise
            except Exception:
                result.update(status="error",reply="An internal error interrupted execution. Check device state before trying again.")
                self.store.finish(request_id,result)
                raise
            if self.config.mode=="demo":
                result["reply"]="Simulation. " + result["reply"]
            self.store.finish(request_id,result)
            return result
