"""World bridge contracts. No Redis daemon, AI provider, or WhatsApp is contacted."""
import asyncio
import json
import os
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from redis.exceptions import ConnectionError
import world_server


class FakeBus:
    instances = []
    fail = False

    def __init__(self):
        self.closed = False
        self.connected = False
        self.events = []
        self.instances.append(self)

    async def connect(self):
        self.connected = True

    async def publish_sensor(self, event):
        if self.fail:
            raise ConnectionError("test Redis unavailable")
        self.events.append(event)

    async def close(self):
        self.closed = True


class WorldServerTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(world_server.app)
        FakeBus.instances.clear()
        FakeBus.fail = False

    def test_world_and_all_local_assets_work_from_another_directory(self):
        old = os.getcwd()
        try:
            with tempfile.TemporaryDirectory() as directory:
                os.chdir(directory)
                page = self.client.get("/")
                self.assertEqual(page.status_code, 200)
                self.assertIn("Architectural cutaway", page.text)
                for file in ["world.js", "world-model.js", "world.css",
                             "vendor/three.module.js", "vendor/OrbitControls.js",
                             "vendor/RoundedBoxGeometry.js", "vendor/THREE-LICENSE.txt"]:
                    response = self.client.get("/static/" + file)
                    self.assertEqual(response.status_code, 200, file)
                    self.assertTrue(response.content, file)
                self.assertNotIn("cdn.jsdelivr.net", page.text)
        finally:
            os.chdir(old)

    def test_unknown_scenario_does_not_connect_to_redis(self):
        with patch("bus.RedisBus", FakeBus):
            response = self.client.post("/inject/not-a-scenario")
        self.assertEqual(response.status_code, 404)
        self.assertFalse(any(b.connected for b in FakeBus.instances))

    def test_scene_uses_existing_sensor_schema_and_closes_connection(self):
        with patch("bus.RedisBus", FakeBus):
            response = self.client.post("/inject/movie_night")
        self.assertEqual(response.json(), {"ok": True, "scenario": "movie_night"})
        bus = FakeBus.instances[-1]
        self.assertTrue(bus.closed)
        self.assertEqual(
            [(e.room, e.sensor_type, e.value) for e in bus.events],
            [("scenes", "active_scene", "movie_night"),
             ("living_room", "lamp_brightness", 20),
             ("living_room", "ac_status", "on")],
        )

    def test_unavailable_redis_returns_actionable_status_and_closes(self):
        FakeBus.fail = True
        with patch("bus.RedisBus", FakeBus):
            response = self.client.post("/inject/morning")
        self.assertEqual(response.status_code, 503)
        self.assertIn("Redis unavailable", response.json()["detail"])
        self.assertTrue(FakeBus.instances[-1].closed)

    def test_ping_still_uses_existing_contract(self):
        response = self.client.get("/ping")
        self.assertEqual(response.json()["status"], "alive")
        self.assertEqual(response.json()["service"], "home-brain-council")

    def test_sse_skips_bad_payloads_preserves_channel_and_cleans_up(self):
        class PubSub:
            closed = False
            pattern = None

            def __init__(self):
                self.messages = iter([
                    {"type": "pmessage", "channel": "home/kitchen/smoke", "data": "{bad"},
                    {"type": "pmessage", "channel": "home/kitchen/smoke", "data": "42"},
                    {"type": "pmessage", "channel": "home/kitchen/smoke",
                     "data": json.dumps({"value": "detected", "anomaly": True})},
                    None,
                ])

            async def psubscribe(self, pattern):
                self.pattern = pattern

            async def get_message(self, **_):
                try:
                    return next(self.messages)
                except StopIteration:
                    raise ConnectionError("test end")

            async def aclose(self):
                self.closed = True

        class Redis:
            closed = False

            def __init__(self):
                self.ps = PubSub()

            def pubsub(self):
                return self.ps

            async def aclose(self):
                self.closed = True

        class Request:
            async def is_disconnected(self):
                return False

        redis = Redis()

        async def collect():
            response = await world_server.events(Request())
            return [part async for part in response.body_iterator]

        with patch.object(world_server.aioredis, "Redis", return_value=redis):
            chunks = asyncio.run(collect())
        self.assertEqual(redis.ps.pattern, "home/*")
        self.assertTrue(redis.closed)
        self.assertTrue(redis.ps.closed)
        data = [json.loads(s[6:]) for s in chunks if s.startswith("data: ")]
        self.assertEqual(data, [{"channel": "home/kitchen/smoke",
                                 "data": {"value": "detected", "anomaly": True}}])
        self.assertIn(": heartbeat\n\n", chunks)
        self.assertIn('event: status\ndata: {"status":"unavailable"}\n\n', chunks)

    def test_sse_disconnect_releases_pubsub(self):
        class PubSub:
            closed = False
            async def psubscribe(self, _):
                pass
            async def aclose(self):
                self.closed = True

        class Redis:
            closed = False
            ps = PubSub()
            def pubsub(self):
                return self.ps
            async def aclose(self):
                self.closed = True

        class Request:
            async def is_disconnected(self):
                return True

        redis = Redis()
        async def collect():
            response = await world_server.events(Request())
            async for _ in response.body_iterator:
                pass
        with patch.object(world_server.aioredis, "Redis", return_value=redis):
            asyncio.run(collect())
        self.assertTrue(redis.ps.closed)
        self.assertTrue(redis.closed)


if __name__ == "__main__":
    unittest.main()
