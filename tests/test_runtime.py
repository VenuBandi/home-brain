"""Event-loop responsiveness, subscription routing and notification contracts."""
import asyncio
import json
import os
import threading
import unittest
from unittest.mock import AsyncMock, patch

from agents.inference import infer
from agents.ollama_triage import OllamaTriage
from bus import RedisBus
from comms.whatsapp import WhatsAppMessenger


class RuntimeTests(unittest.IsolatedAsyncioTestCase):
    async def test_local_inference_keeps_event_loop_responsive(self):
        started, release = threading.Event(), threading.Event()

        def local_chat(**kwargs):
            started.set()
            if not release.wait(2):
                raise RuntimeError("Event loop was blocked by local inference")
            return {"message": {"content": "Local response"}}

        with patch("agents.inference._ollama.chat", side_effect=local_chat), patch.dict(os.environ, {"LOCAL_FALLBACK_MODEL": "test-local"}):
            task = asyncio.create_task(infer("unused", [{"role": "user", "content": "test"}], force_local=True))
            try:
                for _ in range(100):
                    if started.is_set():
                        break
                    await asyncio.sleep(.001)
                self.assertTrue(started.is_set())
                release.set()
                self.assertEqual(await task, ("Local response", "ollama:test-local"))
            finally:
                release.set()
                if not task.done():
                    await task

    async def test_clear_event_sensors_do_not_trigger_model_calls(self):
        bus = AsyncMock()
        agent = OllamaTriage(bus)
        with patch("agents.ollama_triage.ollama.chat") as chat:
            for sensor, value in [("smoke", "clear"), ("water", "dry"), ("electric_field", "normal")]:
                await agent.on_event("home/kitchen/" + sensor,
                                     {"sensor_type": sensor, "room": "kitchen", "value": value})
            chat.assert_not_called()

    async def test_exact_and_pattern_subscriptions_dispatch_and_close(self):
        class PubSub:
            async def subscribe(self, *channels):
                self.exact = channels

            async def psubscribe(self, *channels):
                self.patterns = channels

            async def listen(self):
                for kind, channel in [("message", "home/alerts"), ("pmessage", "home/kitchen/door")]:
                    yield {"type": kind, "channel": channel, "data": json.dumps({"value": "test"})}

            async def aclose(self):
                self.closed = True

        ps = PubSub()
        bus = RedisBus()
        bus._redis = type("Redis", (), {"pubsub": lambda _: ps})()
        handler = AsyncMock()
        await bus.subscribe(["home/alerts", "home/*/door"], handler)
        self.assertEqual(ps.exact, ("home/alerts",))
        self.assertEqual(ps.patterns, ("home/*/door",))
        self.assertEqual(handler.await_count, 2)
        self.assertTrue(ps.closed)

    async def test_whatsapp_without_chat_id_returns_false_without_network(self):
        with patch.dict(os.environ, {"AGENT_COUNCIL_CHAT_ID": ""}), patch("comms.whatsapp.httpx.AsyncClient") as client:
            self.assertFalse(await WhatsAppMessenger().send("local test"))
            client.assert_not_called()

    async def test_whatsapp_transport_reports_success_and_failure(self):
        for status, expected in [(201, True), (401, False)]:
            with self.subTest(status=status), patch.dict(os.environ, {"AGENT_COUNCIL_CHAT_ID": "test-chat", "BEEPER_TOKEN": "test-only"}):
                client = AsyncMock()
                client.post.return_value = type("Response", (), {"status_code": status, "text": "test response"})()
                manager = AsyncMock()
                manager.__aenter__.return_value = client
                with patch("comms.whatsapp.httpx.AsyncClient", return_value=manager):
                    self.assertIs(await WhatsAppMessenger().send("test-only notification"), expected)


if __name__ == "__main__":
    unittest.main()
