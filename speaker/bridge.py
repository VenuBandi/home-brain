"""Map real Home Assistant sensor states into the existing Redis sensor contract."""
import asyncio
import math
import os
from datetime import datetime, timezone
from urllib.parse import urlsplit

import httpx

from speaker.schema import SensorBinding, local_url


def redis_endpoint(url: str):
    parsed=urlsplit(url)
    if parsed.scheme!="redis" or parsed.username or parsed.password or not parsed.hostname:
        raise ValueError("Use a local redis://host:port/database URL without inline credentials")
    local_url("http://"+parsed.netloc)
    if parsed.query or parsed.fragment:
        raise ValueError("Redis URLs must not contain query strings")
    return url


def sensor_event(binding: SensorBinding, raw: dict):
    state=raw.get("state")
    if state in {None,"unavailable","unknown"}:
        return None
    if binding.active_value is not None:
        if state not in {"on","off"}:
            return None
        value=binding.active_value if state=="on" else binding.inactive_value
        anomaly=state=="on"
    else:
        try:
            value=float(state)
        except (ValueError,TypeError):
            return None
        if not math.isfinite(value):
            return None
        # Do not silently mix Fahrenheit, W/kW, or different moisture scales.
        actual_unit=raw.get("attributes",{}).get("unit_of_measurement")
        if actual_unit!=binding.unit:
            return None
        anomaly=(binding.above is not None and value>binding.above) or (binding.below is not None and value<binding.below)
    return {"room":binding.room,"sensor_type":binding.sensor_type,"value":value,"unit":binding.unit,
        "timestamp":datetime.now(timezone.utc).isoformat(),"anomaly":anomaly,
        "anomaly_detail":"Configured physical sensor threshold" if anomaly else "",
        "source":"home_assistant","entity_id":binding.entity_id}


async def relay_sensors(engine,redis_url):
    if engine.config.mode!="home_assistant" or not engine.config.sensors:
        raise ValueError("Sensor relay requires home_assistant mode and explicit sensor mappings")
    import redis.asyncio as redis
    client=redis.from_url(redis_endpoint(redis_url),password=os.getenv("REDIS_PASSWORD") or None,decode_responses=True)
    headers={"Authorization":"Bearer "+os.environ["HOME_ASSISTANT_TOKEN"]}
    try:
        print("Relaying configured physical sensor states to Redis. Run main.py --no-simulation.",flush=True)
        while True:
            for binding in engine.config.sensors:
                try:
                    response=await engine.client.get(engine.config.home_assistant_url+"/api/states/"+binding.entity_id,headers=headers)
                    response.raise_for_status()
                    event=sensor_event(binding,response.json())
                    if event:
                        import json
                        await client.publish(f"home/{binding.room}/{binding.sensor_type}",json.dumps(event))
                    else:
                        print(f"Skipped unavailable or incompatible sensor: {binding.entity_id}",flush=True)
                except (httpx.HTTPError,ValueError):
                    print(f"Could not read configured sensor: {binding.entity_id}",flush=True)
            await asyncio.sleep(3)
    finally:
        await client.aclose()
