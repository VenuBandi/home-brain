"""Speaker protocol, execution, privacy-routing, and failure-recovery contracts.

Speech models and physical devices are not emulated as proof of field performance.
HTTP fixtures exercise the actual request/response boundary without using credentials.
"""
import asyncio
import io
import json
import os
import tempfile
import threading
from types import SimpleNamespace
import unittest
import wave
from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx
from pydantic import ValidationError

from speaker.api import create_app
from speaker.bridge import redis_endpoint, sensor_event
from speaker.intents import parse_command
from speaker.runtime import HomeAssistantAdapter, SpeakerEngine
from speaker.schema import Action, Plan, SensorBinding, load_settings, local_url
from speaker.speech import Speech, inspect_wav, pcm_wav


class SpeakerContracts(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.config=load_settings().model_copy(update={"state_path":str(Path(self.temp.name)/"state.sqlite3")})

    def tearDown(self):
        self.temp.cleanup()

    async def test_scene_persists_across_restart_and_replay_does_not_execute_twice(self):
        first=SpeakerEngine(self.config)
        result=await first.handle("Hey Jemm, movie night", "movie-1")
        self.assertEqual(result["status"],"completed")
        self.assertEqual(result["source"],"simulated")
        self.assertTrue(result["reply"].startswith("Simulation."))
        await first.close()
        second=SpeakerEngine(self.config)
        try:
            second.adapter.execute=AsyncMock(side_effect=AssertionError("Must not execute twice"))
            replay=await second.handle("Hey Jemm, movie night","movie-1")
            self.assertTrue(replay["replayed"])
            self.assertEqual((await second.adapter.read("living_room_lights"))["brightness"],15)
            with self.assertRaisesRegex(ValueError,"different command"):
                await second.handle("turn off bedroom lights","movie-1")
        finally:
            await second.close()

    async def test_concurrent_retries_actuate_once(self):
        engine=SpeakerEngine(self.config)
        original=engine.adapter.execute
        engine.adapter.execute=AsyncMock(side_effect=original)
        try:
            results=await asyncio.gather(*(engine.handle("turn on bedroom lights","same") for _ in range(4)))
            self.assertEqual(engine.adapter.execute.await_count,1)
            self.assertEqual(sum(r["replayed"] for r in results),3)
        finally:
            await engine.close()

    async def test_crash_reservation_is_not_silently_retried(self):
        engine=SpeakerEngine(self.config)
        text="turn off bedroom lights"
        import hashlib
        digest=hashlib.sha256((text+self.config.model_dump_json()).encode()).hexdigest()
        engine.store.reserve("unfinished",digest)
        try:
            with self.assertRaisesRegex(ValueError,"incomplete"):
                await engine.handle(text,"unfinished")
        finally:
            await engine.close()

    async def test_rejected_commands_have_no_device_side_effect(self):
        engine=SpeakerEngine(self.config)
        engine.adapter.execute=AsyncMock(side_effect=AssertionError("Unsafe action reached adapter"))
        try:
            for text in ["unlock the front door", "dim bedroom lights to 150 percent",
                         "set living room thermostat to 60 degrees", "turn on mystery outlet",
                         "turn on bedroom lights and disable the alarm"]:
                result=await engine.handle(text)
                self.assertEqual(result["status"],"failed",text)
                self.assertEqual(result["steps"],[],text)
            engine.adapter.execute.assert_not_called()
        finally:
            await engine.close()

    def test_numeric_and_domain_validation(self):
        for value in [True,float("nan"),float("inf")]:
            with self.assertRaises(ValidationError):
                Action(target="bedroom_lights",operation="brightness",value=value)
        with self.assertRaises(ValueError):
            self.config.validate_plan(Plan(actions=[Action(target="bedroom_fan",operation="brightness",value=50)]))
        self.assertEqual(parse_command("Turn the bedroom lights off, please",self.config).actions[0].operation,"off")
        self.assertEqual(parse_command("set lounge lights to 30 percent",self.config).actions[0].value,30)

    async def test_local_llm_is_proposal_only_and_uses_no_cloud_endpoint(self):
        config=self.config.model_copy(update={"planner_model":"local-test-model"})
        requests=[]
        def respond(request):
            requests.append(request)
            return httpx.Response(200,json={"message":{"content":json.dumps({"actions":[{"target":"bedroom_lights","operation":"off"}]})}})
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            engine=SpeakerEngine(config,client=client)
            engine.adapter.execute=AsyncMock()
            try:
                result=await engine.handle("Make the bedroom more restful")
                self.assertEqual(result["status"],"proposed")
                engine.adapter.execute.assert_not_called()
                self.assertEqual(str(requests[0].url),"http://127.0.0.1:11434/api/chat")
            finally:
                await engine.close()

    async def test_device_feedback_is_required_after_successful_service_call(self):
        state={"state":"off","attributes":{"brightness":0}}
        methods=[]
        def respond(request):
            methods.append((request.method,request.url.path))
            self.assertEqual(request.headers["authorization"],"Bearer test-only-token")
            return httpx.Response(200,json=[] if request.method=="POST" else state)
        config=self.config.model_copy(update={"mode":"home_assistant","confirmation_seconds":.05})
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            adapter=HomeAssistantAdapter(config,client,"test-only-token")
            engine=SpeakerEngine(config,client=client,adapter=adapter)
            try:
                result=await engine.handle("turn on bedroom lights")
                self.assertEqual(result["status"],"unconfirmed")
                self.assertNotIn("is on",result["reply"])
                self.assertIn(("POST","/api/services/light/turn_on"),methods)
            finally:
                await engine.close()

    async def test_real_adapter_sends_brightness_and_reads_back_device_state(self):
        state={"state":"off","attributes":{"brightness":0}}
        def respond(request):
            if request.method=="POST":
                data=json.loads(request.content)
                self.assertEqual(data,{"entity_id":"light.bedroom","brightness_pct":40})
                state.update(state="on",attributes={"brightness":102})
                return httpx.Response(200,json=[])
            return httpx.Response(200,json=state)
        config=self.config.model_copy(update={"mode":"home_assistant"})
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            engine=SpeakerEngine(config,client=client,adapter=HomeAssistantAdapter(config,client,"test"))
            try:
                result=await engine.handle("dim bedroom lights to 40 percent")
                self.assertEqual(result["status"],"completed")
                self.assertEqual(result["source"],"home_assistant_reported")
                self.assertTrue(result["steps"][0]["confirmed"])
            finally:
                await engine.close()

    async def test_scene_failure_records_partial_result_without_claiming_all_steps_worked(self):
        engine=SpeakerEngine(self.config)
        original=engine.adapter.execute
        async def fail_second(action):
            if action.target=="living_room_thermostat":
                raise httpx.ConnectError("unavailable")
            return await original(action)
        engine.adapter.execute=fail_second
        try:
            result=await engine.handle("movie night")
            self.assertEqual(result["status"],"partial")
            self.assertEqual(len(result["steps"]),1)
            self.assertNotIn("setpoint is",result["reply"])
        finally:
            await engine.close()

    async def test_thermostat_uses_home_assistant_unit_system_before_actuation(self):
        for unit,expected in [("°C","completed"),("°F","failed")]:
            state={"state":"cool","attributes":{"temperature":22,"hvac_modes":["off","cool"]}}
            posts=[]
            def respond(request):
                if request.url.path=="/api/config":
                    return httpx.Response(200,json={"unit_system":{"temperature":unit}})
                if request.method=="POST":
                    posts.append(json.loads(request.content));state["attributes"]["temperature"]=24
                    return httpx.Response(200,json=[])
                return httpx.Response(200,json=state)
            config=self.config.model_copy(update={"mode":"home_assistant"})
            async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
                engine=SpeakerEngine(config,client=client,adapter=HomeAssistantAdapter(config,client,"test"))
                try:
                    result=await engine.handle("set living room thermostat to 24 degrees Celsius")
                    self.assertEqual(result["status"],expected)
                    self.assertEqual(len(posts),1 if unit=="°C" else 0)
                finally:
                    await engine.close()

    def test_local_addresses_and_model_names_are_enforced(self):
        for url in ["https://example.com","https://8.8.8.8","http://localhost.evil.test",
                    "http://user:secret@127.0.0.1:8081","http://127.0.0.1:abc"]:
            with self.assertRaises(ValueError,msg=url):local_url(url)
        for url in ["http://127.0.0.1:8081","http://192.168.1.2:8123","http://[::1]:5000"]:
            self.assertEqual(local_url(url),url)
        data=self.config.model_dump()
        data["planner_model"]="gemma:cloud"
        with self.assertRaises(ValidationError):type(self.config).model_validate(data)
        with self.assertRaises(ValueError):redis_endpoint("redis://public.example:6379/0")

    def test_real_sensor_mapping_does_not_turn_unknown_or_wrong_units_into_normal(self):
        temperature=SensorBinding(entity_id="sensor.kitchen_temperature",room="kitchen",sensor_type="temperature",unit="°C",above=40)
        self.assertIsNone(sensor_event(temperature,{"state":"unknown"}))
        self.assertIsNone(sensor_event(temperature,{"state":"120","attributes":{"unit_of_measurement":"°F"}}))
        self.assertTrue(sensor_event(temperature,{"state":"45","attributes":{"unit_of_measurement":"°C"}})["anomaly"])
        smoke=SensorBinding(entity_id="binary_sensor.kitchen_smoke",room="kitchen",sensor_type="smoke",unit="event",active_value="detected")
        self.assertEqual(sensor_event(smoke,{"state":"on"})["value"],"detected")
        self.assertFalse(sensor_event(smoke,{"state":"off"})["anomaly"])

    async def test_wav_validation_and_actual_speech_http_payloads(self):
        audio=pcm_wav(b"\0\0"*16000)
        self.assertEqual(inspect_wav(audio),1)
        for invalid in [b"bad",audio[:60],pcm_wav(b""),pcm_wav(b"\0\0"*16000,8000)]:
            with self.assertRaises(ValueError):inspect_wav(invalid)
        def respond(request):
            if request.url.path=="/inference":
                self.assertIn(b'filename="command.wav"',request.content)
                return httpx.Response(200,json={"text":"turn off bedroom lights"})
            self.assertEqual(request.url.path,"/synthesize")
            self.assertEqual(json.loads(request.content)["text"],"Confirmed.")
            return httpx.Response(200,content=audio,headers={"content-type":"audio/wav"})
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            speech=Speech(self.config,client)
            self.assertEqual(await speech.transcribe(audio),"turn off bedroom lights")
            self.assertEqual(await speech.synthesize("Confirmed."),audio)

    async def test_api_auth_audio_limit_and_request_replay(self):
        engine=SpeakerEngine(self.config)
        app=create_app(self.config,engine=engine,token="test-token")
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url="http://speaker") as client:
                body={"text":"turn on bedroom lights","request_id":"api-1"}
                self.assertEqual((await client.post("/v1/command",json=body)).status_code,401)
                headers={"Authorization":"Bearer test-token"}
                self.assertEqual((await client.post("/v1/command",headers=headers,json=body)).json()["status"],"completed")
                self.assertTrue((await client.post("/v1/command",headers=headers,json=body)).json()["replayed"])
                self.assertEqual((await client.post("/v1/audio",headers=headers,content=b"x"*512001)).status_code,413)
                self.assertEqual((await client.post("/v1/audio",headers=headers,content=b"not audio")).status_code,422)
        await engine.close()

    async def test_api_without_configured_token_fails_closed(self):
        engine=SpeakerEngine(self.config)
        app=create_app(self.config,engine=engine,token="")
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url="http://speaker") as client:
                self.assertFalse((await client.get("/healthz")).json()["command_api_enabled"])
                self.assertEqual((await client.post("/v1/command",json={"text":"movie night"})).status_code,503)
        await engine.close()

    async def test_cancelling_wake_mode_releases_waiting_worker(self):
        from speaker.__main__ import run
        started,stopped=threading.Event(),threading.Event()
        def detector(path,device,threshold,stop):
            started.set()
            if not stop.wait(2):
                raise AssertionError("Cancelled listener left the audio worker alive")
            stopped.set()
            return False
        args=SimpleNamespace(command="listen",wake_model="test.onnx",device=None)
        with patch("speaker.__main__.wait_for_wake",side_effect=detector), \
                patch("speaker.__main__.audio_modules",side_effect=RuntimeError("No hardware in this test")):
            task=asyncio.create_task(run(args,self.config))
            for _ in range(100):
                if started.is_set():break
                await asyncio.sleep(.001)
            self.assertTrue(started.is_set())
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):await task
            self.assertTrue(await asyncio.to_thread(stopped.wait,1))


class OnPremisesIntegration(unittest.IsolatedAsyncioTestCase):
    async def test_model_gateway_is_never_called_in_local_inference_mode(self):
        from agents.inference import infer
        with patch.dict(os.environ,{"LOCAL_INFERENCE_ONLY":"1","LOCAL_FALLBACK_MODEL":"local-test","OLLAMA_HOST":"http://127.0.0.1:11434"}), \
                patch("agents.inference._omniroute_chat",new_callable=AsyncMock) as gateway, \
                patch("agents.inference.local_chat",new_callable=AsyncMock,return_value={"message":{"content":"local answer"}}):
            self.assertEqual(await infer("openai/gpt-4o",[]),("local answer","ollama:local-test"))
            gateway.assert_not_called()

    async def test_local_mode_rejects_ollama_cloud_alias_before_network(self):
        from agents.inference import infer
        with patch.dict(os.environ,{"LOCAL_INFERENCE_ONLY":"1","LOCAL_FALLBACK_MODEL":"model:cloud"}), \
                patch("agents.inference._ollama.chat") as local:
            with self.assertRaises(ValueError):await infer("unused",[])
            local.assert_not_called()

    async def test_strict_local_transport_ignores_environment_proxy_and_redirects(self):
        from agents.inference import local_chat
        response=httpx.Response(200,json={"message":{"content":"local"}},request=httpx.Request("POST","http://127.0.0.1:11434/api/chat"))
        with patch.dict(os.environ,{"LOCAL_INFERENCE_ONLY":"1","OLLAMA_HOST":"http://127.0.0.1:11434"}), \
                patch("agents.inference.httpx.AsyncClient") as constructor:
            constructor.return_value.__aenter__.return_value.post=AsyncMock(return_value=response)
            self.assertEqual((await local_chat("local-test",[]))["message"]["content"],"local")
            self.assertFalse(constructor.call_args.kwargs["trust_env"])
            self.assertFalse(constructor.call_args.kwargs["follow_redirects"])

    async def test_disabled_whatsapp_does_not_contact_beeper(self):
        from comms.whatsapp import WhatsAppMessenger
        with patch.dict(os.environ,{"ENABLE_WHATSAPP":"false","AGENT_COUNCIL_CHAT_ID":"test"}), \
                patch("comms.whatsapp.httpx.AsyncClient") as client:
            self.assertFalse(await WhatsAppMessenger().send("local mode"))
            client.assert_not_called()

    async def test_physical_sensor_mode_does_not_fabricate_camera_confirmation(self):
        from agents.vision_agent import VisionAgent
        bus=AsyncMock()
        with patch("agents.vision_agent.infer",new_callable=AsyncMock) as inference:
            await VisionAgent(bus,None).on_event("home/alerts",{"severity":"HIGH","room":"kitchen","alert_id":"a-1"})
            inference.assert_not_called()
            message=bus.publish_council.call_args.args[0]
            self.assertIn("unavailable",message.content)
            self.assertEqual(message.ref_alert_id,"a-1")
