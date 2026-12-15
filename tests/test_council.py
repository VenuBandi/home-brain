"""Council coordination tests. Inference and notification transports are stubbed."""
import asyncio
import unittest
from unittest.mock import AsyncMock, patch

from agents.orchestrator import Orchestrator
from agents.gpt_analyst import GPTAnalyst
from agents.nvidia_analyst import NvidiaAnalyst
from agents.muse_agent import MuseAgent
from bus import CH_ALERT, CH_COUNCIL, CH_DECISION


class RecordingBus:
    def __init__(self):
        self.published = []
        self.council = []

    async def publish(self, channel, data):
        self.published.append((channel, data))

    async def publish_council(self, message):
        self.council.append(message)


class CouncilTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.bus = RecordingBus()
        self.messenger = AsyncMock()
        self.messenger.send.return_value = True
        self.agent = Orchestrator(self.bus, self.messenger, collection_window=.01)
        self.addAsyncCleanup(self.agent.stop)
        self.infer = AsyncMock(return_value=("Test recommendation", "test:stub"))
        self.infer_patch = patch("agents.orchestrator.infer", self.infer)
        self.infer_patch.start()
        self.addCleanup(self.infer_patch.stop)

    async def alert(self, ref="alert-a"):
        await self.agent.on_event(CH_ALERT, {
            "alert_id": ref, "severity": "HIGH", "room": "kitchen",
            "category": "fire", "description": "Simulated smoke",
        })

    async def opinion(self, agent, content, ref="alert-a", kind="verdict"):
        await self.agent.on_event(CH_COUNCIL, {
            "ref_alert_id": ref, "from_agent": agent, "content": content,
            "message_type": kind,
        })

    async def finish(self, ref="alert-a"):
        await self.agent._decision_tasks[ref]

    async def test_collection_returns_to_subscription_before_deciding(self):
        await self.alert()
        self.infer.assert_not_awaited()
        await self.opinion("fast", "Check the kitchen circuit")
        await self.finish()
        prompt = self.infer.await_args.kwargs["messages"][-1]["content"]
        self.assertIn("Check the kitchen circuit", prompt)
        self.assertEqual(self.bus.published[-1][0], CH_DECISION)
        self.assertEqual(self.bus.published[-1][1]["agents_consulted"], 1)

    async def test_all_specialist_message_types_are_correlated_and_deduplicated(self):
        await self.alert()
        for who, kind in [("fast", "verdict"), ("gpt", "pattern-analysis"),
                          ("nvidia", "systems-analysis"), ("muse", "automation-suggestion")]:
            await self.opinion(who, who + " opinion", kind=kind)
        await self.opinion("gpt", "updated gpt opinion", kind="pattern-analysis")
        await self.opinion("other", "Unrelated incident", ref="another-alert")
        await self.finish()
        prompt = self.infer.await_args.kwargs["messages"][-1]["content"]
        self.assertIn("updated gpt opinion", prompt)
        self.assertNotIn("Unrelated incident", prompt)
        payload = self.bus.published[-1][1]
        self.assertEqual(payload["agents_consulted"], 4)
        self.assertEqual(payload["inference_source"], "test:stub")
        self.assertTrue(payload["notification_delivered"])

    async def test_simultaneous_alerts_keep_separate_opinions(self):
        await self.alert("a")
        await self.alert("b")
        await self.opinion("fast", "Only incident A", ref="a")
        await self.opinion("vision", "Only incident B", ref="b")
        await asyncio.gather(*list(self.agent._decision_tasks.values()))
        prompts = [call.kwargs["messages"][-1]["content"] for call in self.infer.await_args_list]
        self.assertEqual(sum("Only incident A" in p for p in prompts), 1)
        self.assertEqual(sum("Only incident B" in p for p in prompts), 1)
        self.assertFalse(any("Only incident A" in p and "Only incident B" in p for p in prompts))

    async def test_duplicate_alert_does_not_restart_window_or_double_post(self):
        await self.alert()
        task = self.agent._decision_tasks["alert-a"]
        await self.alert()
        self.assertIs(self.agent._decision_tasks["alert-a"], task)
        await self.finish()
        self.infer.assert_awaited_once()
        self.messenger.send.assert_awaited_once()

    async def test_missing_opinions_and_failed_notification_are_reported_honestly(self):
        self.messenger.send.return_value = False
        await self.alert()
        await self.finish()
        payload = self.bus.published[-1][1]
        self.assertEqual(payload["agents_consulted"], 0)
        self.assertEqual(payload["responding_agents"], [])
        self.assertFalse(payload["notification_delivered"])
        self.assertIn("No council input.", self.infer.await_args.kwargs["messages"][-1]["content"])

    async def test_duplicate_during_inference_does_not_schedule_a_second_decision(self):
        entered, release = asyncio.Event(), asyncio.Event()

        async def blocked_inference(**kwargs):
            entered.set()
            await release.wait()
            return "Test recommendation", "test:stub"

        self.infer.side_effect = blocked_inference
        await self.alert()
        task = self.agent._decision_tasks["alert-a"]
        await entered.wait()
        await self.alert()
        self.assertIs(self.agent._decision_tasks["alert-a"], task)
        release.set()
        await task
        self.infer.assert_awaited_once()

    async def test_stop_cancels_pending_decisions(self):
        self.agent.collection_window = 30
        await self.alert()
        await self.agent.stop()
        self.assertFalse(self.agent._pending)
        self.assertFalse(self.agent._decision_tasks)
        self.infer.assert_not_awaited()

    async def test_low_severity_and_missing_alert_id_do_not_schedule_decisions(self):
        await self.agent.on_event(CH_ALERT, {"severity": "LOW", "alert_id": "low"})
        await self.agent.on_event(CH_ALERT, {"severity": "HIGH"})
        self.assertFalse(self.agent._decision_tasks)

    async def test_specialists_include_alert_reference_in_published_messages(self):
        for cls, module in [(GPTAnalyst, "gpt_analyst"), (NvidiaAnalyst, "nvidia_analyst"),
                            (MuseAgent, "muse_agent")]:
            with self.subTest(agent=module), patch("agents." + module + ".infer",
                                                  new=AsyncMock(return_value=("Specialist opinion", "test:stub"))):
                bus = RecordingBus()
                await cls(bus).on_event(CH_ALERT, {"alert_id": "correlate-me", "severity": "HIGH",
                                                  "description": "Simulated test alert"})
                self.assertEqual(bus.council[-1].ref_alert_id, "correlate-me")

    def test_invalid_collection_window_is_rejected(self):
        for value in [-1, float("nan"), float("inf")]:
            with self.assertRaises(ValueError):
                Orchestrator(self.bus, self.messenger, collection_window=value)


if __name__ == "__main__":
    unittest.main()
