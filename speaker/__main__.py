"""Run: python3 -m speaker --help"""
import argparse
import asyncio
import importlib.util
import json
import os
import threading
from pathlib import Path

import httpx
from dotenv import load_dotenv

from speaker.runtime import SpeakerEngine
from speaker.schema import load_settings
from speaker.speech import Speech, audio_modules, ready_tone, record_utterance, wait_for_wake


async def announce_council(engine, speech, redis_url):
    from speaker.bridge import redis_endpoint
    import redis.asyncio as redis
    client=redis.from_url(redis_endpoint(redis_url),password=os.getenv("REDIS_PASSWORD") or None,decode_responses=True)
    try:
        async with client.pubsub() as subscription:
            await subscription.subscribe("home/decisions")
            print("Listening for council recommendations. No device actions are executed.",flush=True)
            async for event in subscription.listen():
                if event["type"]!="message":
                    continue
                try:
                    decision=json.loads(event["data"])
                    text=decision.get("decision","")
                    if not isinstance(text,str) or not text.strip():
                        continue
                    await speech.say("The home council recommends: "+text[:900])
                except (ValueError,KeyError,httpx.HTTPError):
                    print("Could not announce this council event.",flush=True)
    finally:
        await client.aclose()


async def run(args,config):
    engine=SpeakerEngine(config)
    speech=Speech(config,engine.client)
    stop=threading.Event()
    try:
        if args.command=="doctor":
            checks={"mode":config.mode,"microphone_packages":all(importlib.util.find_spec(p) for p in ["numpy","sounddevice"]),
                    "custom_wake_model":"required only for listen mode", "planner_model":config.planner_model,
                    "home_assistant_token_configured":bool(os.getenv("HOME_ASSISTANT_TOKEN"))}
            for name,url in [("asr",config.asr_url),("tts",config.tts_url)]:
                try:
                    # A 404 at root still proves a local HTTP process responds; not model readiness.
                    response=await engine.client.get(url,timeout=2)
                    checks[name]="HTTP reachable; model readiness requires an audio test" if response.status_code<500 else "HTTP service error"
                except httpx.HTTPError:
                    checks[name]="not reachable"
            print(json.dumps(checks,indent=2));return
        if args.command=="council":
            await announce_council(engine,speech,args.redis_url);return
        if args.command=="sensors":
            from speaker.bridge import relay_sensors
            await relay_sensors(engine,args.redis_url);return
        while True:
            if args.command=="text":
                text=args.text
            else:
                if args.command=="wav":
                    data=Path(args.path).expanduser().read_bytes()
                else:
                    if args.command=="listen":
                        print("Wake detector active. Say the trained phrase, wait for the tone, then speak.",flush=True)
                        woke=await asyncio.to_thread(wait_for_wake,args.wake_model,args.device,.6,stop)
                        if not woke:
                            return
                    await asyncio.to_thread(ready_tone)
                    print("Listening…",flush=True)
                    data=await asyncio.to_thread(record_utterance,args.device,stop_event=stop)
                    if data is None:
                        return
                text=await speech.transcribe(data)
            result=await engine.handle(text,getattr(args,"request_id",None))
            print(json.dumps(result,indent=2),flush=True)
            if args.command in {"record","listen"} or getattr(args,"speak",False):
                # Microphone streams have closed before playback: half-duplex avoids self-triggering.
                await speech.say(result["reply"])
            if args.command!="listen":
                return
    finally:
        stop.set()
        if args.command in {"record","listen","council"} or getattr(args,"speak",False):
            try:
                _,sd=audio_modules()
                sd.stop()
            except RuntimeError:
                pass
        await engine.close()


def main():
    load_dotenv()
    parser=argparse.ArgumentParser(description="Home Brain local speaker prototype")
    parser.add_argument("--config",help="JSON device/scene configuration; default is the labeled demo")
    parser.add_argument("--state",help="Override local SQLite path")
    commands=parser.add_subparsers(dest="command",required=True)
    text=commands.add_parser("text",help="Run the same intent/execution path without audio")
    text.add_argument("text");text.add_argument("--speak",action="store_true");text.add_argument("--request-id")
    wav=commands.add_parser("wav",help="Transcribe an existing 16 kHz mono PCM WAV")
    wav.add_argument("path");wav.add_argument("--speak",action="store_true")
    record=commands.add_parser("record",help="Push-to-talk microphone capture and spoken response")
    record.add_argument("--device",type=int);record.add_argument("--loop",action="store_true")
    listen=commands.add_parser("listen",help="Wake-word activation using an installed .onnx model")
    listen.add_argument("--wake-model",required=True);listen.add_argument("--device",type=int)
    commands.add_parser("doctor",help="Check local dependencies without touching devices")
    commands.add_parser("devices",help="List local audio input/output devices")
    council=commands.add_parser("council",help="Read aloud existing Redis council decisions")
    council.add_argument("--redis-url",default="redis://127.0.0.1:6379/0")
    sensors=commands.add_parser("sensors",help="Relay configured physical Home Assistant sensors to Redis")
    sensors.add_argument("--redis-url",default="redis://127.0.0.1:6379/0")
    serve=commands.add_parser("serve",help="Start the authenticated loopback command/audio API")
    serve.add_argument("--port",type=int,default=8082)
    args=parser.parse_args()
    try:
        if args.command=="devices":
            _,sd=audio_modules();print(sd.query_devices());return
        config=load_settings(args.config)
        if args.state:
            config=config.model_copy(update={"state_path":args.state})
        if args.command=="serve":
            import uvicorn
            from speaker.api import create_app
            uvicorn.run(create_app(config),host="127.0.0.1",port=args.port,workers=1)
        elif args.command=="record":
            # Keep terminal input on the main thread outside asyncio.run, so
            # Ctrl+C while waiting for Enter cannot strand an executor thread.
            while True:
                input("Press Enter to speak (Ctrl+C to quit). ")
                asyncio.run(run(args,config))
                if not args.loop:
                    break
        else:
            asyncio.run(run(args,config))
    except KeyboardInterrupt:
        pass
    except (ValueError,RuntimeError,OSError,httpx.HTTPError) as exc:
        parser.exit(1,f"Speaker could not complete the request: {exc}\n")


if __name__=="__main__":
    main()
