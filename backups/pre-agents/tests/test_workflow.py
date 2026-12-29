"""Offline checks using real LangGraph and disposable SQLite databases."""

import asyncio
import json
import sqlite3
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from avengent.discord_bot.delivery import deliver_one
from avengent.domain import WAITING, InvalidAction, Pause
from avengent.persistence.store import Store
from avengent.workflows.graph import checkpoint_path, config, local_graph, sync_review
from avengent.workflows.pipeline import sync_one
from tests.support import BRIEF, QUOTE, PipelineFixture


class GraphTests(PipelineFixture):
    def setUp(self):
        super().setUp()
        self.bot.store = self.db = Store(self.db.path, "langgraph")

    async def snapshot(self, key):
        async with local_graph(self.db) as graph:
            return await graph.aget_state(config(key))

    async def waiting(self):
        key = await self.draft()
        self.assertEqual(self.db.get(key)["status"], WAITING)
        self.assertIsNone(self.db.claim())
        self.assertTrue(await self.step())
        saved = await self.snapshot(key)
        self.assertEqual(saved.interrupts[0].value, {"task_id": key, "version": 1})
        self.assertNotIn(QUOTE, str(saved.values))
        return key

    async def test_discord_button_resume_after_restart(self):
        key = await self.waiting()
        self.bot.store = self.db = Store(self.db.path)
        self.assertEqual(len(self.db.setup()), 1)
        self.assertEqual(self.db.status_snapshot(key)["engine"], "langgraph")
        channel = SimpleNamespace(send=AsyncMock(return_value=SimpleNamespace(id=11)))
        self.bot.get_partial_messageable = Mock(return_value=channel)
        await deliver_one(self.db, self.bot.send_approval)
        view = channel.send.call_args.kwargs["view"]
        await view.children[0].callback(self.interaction)
        with self.assertRaises(InvalidAction):
            self.db.decide(key, 1, 2, "reject")
        self.assertTrue(await self.step())
        saved = await self.snapshot(key)
        self.assertFalse(saved.interrupts)
        self.assertEqual(saved.values["phase"], "SCRIPT_APPROVED")
        self.assertFalse(await self.step())
        self.provider._send.assert_awaited_once()

    async def test_revision_then_reject(self):
        key = await self.waiting()
        self.db.decide(key, 1, 2, "revise", {"sections": ["hook"], "feedback": "shorter"})
        self.assertIsNone(self.db.take(engine=None))
        await self.step()
        self.assertEqual((await self.snapshot(key)).values["decision"], "revise")
        self.provider._send.return_value = ('{"hook":["Why?"]}', 30, 12)
        await self.step()
        await self.step()
        self.assertEqual((await self.snapshot(key)).interrupts[0].value["version"], 2)
        with self.assertRaises(InvalidAction):
            self.db.decide(key, 1, 2, "approve")
        self.db.decide(key, 2, 2, "reject")
        await self.step()
        self.assertEqual((await self.snapshot(key)).values["phase"], "REJECTED")
        self.assertEqual(self.provider._send.await_count, 2)
        self.assertIsNone(self.db.claim())

    async def test_improvement_branch(self):
        self.settings.improvement_rounds = 2
        key = await self.draft()
        self.assertEqual(self.db.get(key)["status"], "SCRIPT_IMPROVING")
        self.provider._send.return_value = (
            json.dumps(dict(scenes=BRIEF["scenes"], facts=BRIEF["facts"])),
            10,
            5,
        )
        await self.step()
        self.assertEqual(json.loads(self.db.get(key)["script"])["improvement"]["reason"], "NO_GAIN")
        await self.step()
        self.assertEqual(self.db.claim()["version"], 1)
        self.assertEqual(self.provider.preflight.await_count, 2)

    async def test_sync_failure_retry_without_new_content(self):
        key = await self.draft()
        with patch("avengent.workflows.graph.sync_review", side_effect=sqlite3.OperationalError("private")):
            with self.assertLogs(level="ERROR") as logs:
                await self.step()
        self.assertNotIn("private", str(logs.output))
        self.assertIsNone(self.db.claim())
        with self.db.connection(True) as db:
            db.execute("UPDATE workflow_threads SET sync_due=0")
        await self.step()
        self.assertEqual(self.db.claim()["task_id"], key)
        self.provider._send.assert_awaited_once()

    async def test_resume_ack_lost(self):
        key = await self.waiting()
        self.db.decide(key, 1, 2, "approve")
        signal = self.db.claim_signal()
        await sync_review(self.db, signal)
        before = (await self.snapshot(key)).config
        with self.db.connection(True) as db:
            db.execute("UPDATE workflow_threads SET busy_until=0")
        await sync_one(self.db)
        self.assertEqual(before, (await self.snapshot(key)).config)
        self.assertFalse(await self.step())
        self.provider._send.assert_awaited_once()

    async def test_checkpoint_loss_rebuilds_only_gate(self):
        key = await self.waiting()
        self.db.decide(key, 1, 2, "reject")
        # Simulate a fresh SQLite checkpoint location, without deleting files.
        with patch(
            "avengent.workflows.graph.checkpoint_path",
            return_value=checkpoint_path(self.db).with_name("fresh.db"),
        ):
            await self.step()
            self.assertEqual((await self.snapshot(key)).values["phase"], "REJECTED")
        self.provider._send.assert_awaited_once()

    async def test_billing_and_unknown(self):
        self.provider.preflight.side_effect = Pause("BILLING_UNVERIFIED")
        key = await self.draft()
        self.assertEqual(self.db.job_info(key)["reason"], "BILLING_UNVERIFIED")
        self.provider._send.assert_not_awaited()
        self.db.resume(key)
        self.provider.preflight.side_effect = None
        self.provider._send.side_effect = TimeoutError("sensitive")
        await self.step()
        self.assertEqual(self.db.job_info(key)["reason"], "UNKNOWN")
        self.assertFalse(await self.step())
        self.provider._send.assert_awaited_once()

    async def test_mixed_engines_and_equivalent_results(self):
        key = await self.create()
        self.assertIsNone(self.db.take())
        old = Store(self.db.path)
        self.bot.store = old
        legacy = await self.create()
        self.assertEqual(old.status_snapshot(legacy)["engine"], "legacy")
        for _ in range(5):
            self.assertTrue(await self.step())
        self.assertEqual(self.db.get(key)["status"], old.get(legacy)["status"])
        for task in [key, legacy]:
            draft = json.loads(old.get(task)["script"])
            self.assertEqual({field: draft[field] for field in BRIEF}, BRIEF)
        self.assertFalse((await self.snapshot(legacy)).values)
        self.assertEqual(self.provider._send.await_count, 2)

    async def test_concurrent_tasks(self):
        a = await self.create()
        b = await self.create()
        for _ in range(3):
            await asyncio.gather(self.step(), self.step())
        for key in (a, b):
            self.assertEqual(self.db.get(key)["status"], WAITING)
            self.assertEqual((await self.snapshot(key)).interrupts[0].value["task_id"], key)
        self.assertEqual(self.provider._send.await_count, 2)

    async def test_checkpoint_failure_before_send(self):
        key = await self.create()
        with patch("avengent.workflows.graph.checkpoint_path", side_effect=OSError("private")):
            await self.step()
        self.assertEqual(self.db.job_info(key)["reason"], "CHECKPOINT_ERROR")
        self.provider._send.assert_not_awaited()
        self.db.resume(key)
        await self.step()
        self.assertEqual(self.db.get(key)["status"], "SCRIPT_DRAFTING")

    async def test_crash_after_reserve_no_replay(self):
        key = await self.create()
        await self.step()
        with patch("avengent.persistence.store.time.time", return_value=10):
            job = self.db.take("langgraph")
            self.db.reserve(job, "gemini-mock", 10, 6)
            self.assertIsNone(self.db.take(None))
        self.db = Store(self.db.path, "legacy")
        self.db.setup()
        self.assertFalse(await self.step())
        self.assertEqual(self.db.job_info(key)["reason"], "UNKNOWN")
        self.provider._send.assert_not_awaited()

    async def test_concurrent_single_task_daily_limit(self):
        key = await self.create()
        await self.step()
        self.assertEqual(sum(await asyncio.gather(self.step(), self.step())), 1)
        self.provider._send.assert_awaited_once()
        await self.step()
        self.settings.daily = 1
        with self.assertRaises(InvalidAction):
            self.db.decide(key, 1, 2, "revise", {"sections": ["hook"], "feedback": "short"}, (6, 1))
        self.assertEqual(self.db.get(key)["status"], WAITING)
        self.assertEqual(self.db.claim()["version"], 1)

    async def test_checkpoint_payload_excludes_sensitive_data(self):
        key = await self.waiting()
        async with local_graph(self.db) as graph:
            async for saved in graph.aget_state_history(config(key)):
                self.assertLessEqual(
                    set(saved.values), {"task_id", "step", "phase", "version", "decision", "failed"}
                )
        with sqlite3.connect(checkpoint_path(self.db)) as conn:
            data = conn.serialize()
        conn.close()
        for private in (QUOTE, BRIEF["titles"][0], self.settings.key, "example.org/article"):
            self.assertNotIn(private.encode(), data)

    async def test_manual_task_and_bad_config(self):
        with self.assertRaises(ValueError):
            Store(self.db.path, "invalid")
        key = self.db.create(2, "manual", "")
        self.db.submit(key, 2, "manual script", 4)
        self.assertEqual(self.db.status_snapshot(key)["engine"], "legacy")
        self.assertEqual(self.db.claim()["task_id"], key)
        self.assertFalse(await sync_one(self.db))
