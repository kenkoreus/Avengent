"""Offline end-to-end tests for the bounded draft editing loop."""

import json
from unittest.mock import patch

from agents.content.refiner import PHASE
from agents.content.report import markdown
from core.config import Settings
from core.exceptions import Pause
from core.state import WAITING
from infrastructure.repositories import Store
from tests.support import BRIEF, QUOTE, URL, PipelineFixture, response


def patch_text(long=False):
    scene = dict(BRIEF["scenes"][0], visual="Leaf | Sky | Sun | Root")
    if long:
        scene["narration"] = " ".join([QUOTE] * 10)
    return {"scenes": [scene], "facts": BRIEF["facts"]}


class Improvements(PipelineFixture):
    async def test_503_recovers_before_approval(self):
        self.settings.retries = 1
        key = await self.draft()
        with patch.object(self.provider, "_send", self.provider.__class__._send.__get__(self.provider)):
            with patch("aiohttp.ClientSession.post", return_value=response({}, 503)):
                await self.step()
        with self.db.connection(True) as db:
            db.execute("UPDATE jobs SET due=0 WHERE task_id=?", (key,))
        self.answer(patch_text())
        await self.step()
        self.assertEqual(self.db.get(key)["status"], PHASE)
        self.assertIsNone(self.db.claim())

    async def test_503_retries_same_round_then_releases_once(self):
        self.settings.retries = 1
        key = await self.draft()
        del self.provider._send
        with patch("aiohttp.ClientSession.post", return_value=response({}, 503)) as send:
            await self.step()
            self.assertEqual(self.db.get(key)["status"], "RETRY_PENDING")
            self.assertIsNone(self.db.claim())
            searches = self.search.find.await_count
            with self.db.connection(True) as db:
                db.execute("UPDATE jobs SET due=0 WHERE task_id=?", (key,))
            await self.step()
            self.assertEqual(self.search.find.await_count, searches)
            self.assertEqual(send.call_count, 2)
        self.final(key, "PROVIDER_503")

    def setUp(self):
        super().setUp()
        self.settings.improvement_rounds = 2

    def answer(self, data):
        self.provider._send.return_value = (json.dumps(data), 100, 80)

    def final(self, key, reason):
        row = self.db.get(key)
        self.assertEqual(row["status"], WAITING)
        self.assertEqual(row["script_version"], 1)
        brief = json.loads(row["script"])
        self.assertEqual(brief["improvement"]["reason"], reason)
        self.assertEqual(brief["quality"]["score"], max(brief["improvement"]["scores"]))
        self.assertIn(reason, markdown(brief, key, 1))
        history = brief["improvement"]
        if len(history["scores"]) > 1:
            self.assertEqual([row["score"] for row in history["comparison"]], history["scores"])
            self.assertIn("So sánh bản nháp", markdown(brief, key, 1))
            self.assertIn(f"| {history['selected_round']} ✓ |", markdown(brief, key, 1))
        self.assertEqual(self.db.claim()["version"], 1)
        self.assertIsNone(self.db.claim())
        self.assertIsNone(self.db.take())
        return brief

    async def test_target_met_initially(self):
        self.answer(dict(BRIEF, **patch_text(True)))
        key = await self.draft()
        self.final(key, "TARGET_MET")
        self.provider._send.assert_awaited_once()

    async def test_exactly_eighty_goes_to_review(self):
        # A short narration with matching scene pacing, one domain and a duration warning.
        scene = dict(BRIEF["scenes"][0], narration=" ".join([QUOTE] * 7), visual="Leaf | Root | Sun | Soil")
        self.answer(dict(BRIEF, scenes=[scene]))
        key = await self.draft()
        self.assertEqual(self.final(key, "TARGET_MET")["quality"]["score"], 80)

    async def test_existing_task_without_opt_in(self):
        key = self.db.create(2, "topic", "", dict(language="vi", minutes=1, urls=[URL]), 4)
        await self.step()
        await self.step()
        self.assertEqual(self.db.get(key)["status"], WAITING)
        self.assertNotIn("improvement", json.loads(self.db.get(key)["script"]))
        self.provider._send.assert_awaited_once()

    async def test_disable_between_rounds(self):
        key = await self.draft()
        self.settings.improvement_rounds = 0
        await self.step()
        self.final(key, "ROUND_LIMIT")
        self.provider._send.assert_awaited_once()

    async def test_two_rounds_restart_and_scope(self):
        key = await self.draft()
        self.assertEqual(self.db.get(key)["status"], PHASE)
        self.assertEqual(self.db.get(key)["script_version"], 0)
        self.assertIsNone(self.db.claim())
        self.answer(patch_text())
        await self.step()
        payload = self.provider._send.call_args.args[0]
        fields = payload["generationConfig"]["responseJsonSchema"]["properties"]
        self.assertEqual(set(fields), {"scenes", "facts"})
        self.assertEqual(self.db.get(key)["status"], PHASE)
        self.assertIsNone(self.db.claim())
        self.db = Store(self.db.path)
        self.assertFalse(self.db.setup())
        self.answer(patch_text(True))
        await self.step()
        result = self.final(key, "TARGET_MET")
        self.assertEqual(result["improvement"]["selected_round"], 2)
        self.assertEqual(result["hook"], BRIEF["hook"])
        self.assertEqual(self.provider.preflight.await_count, 3)
        with self.db.connection() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM draft_candidates").fetchone()[0], 3)
            self.assertEqual(db.execute("SELECT count(*) FROM script_versions").fetchone()[0], 1)
            self.assertEqual(db.execute("SELECT count(*) FROM calls").fetchone()[0], 3)
        self.db.decide(key, 1, 2, "revise", dict(sections=["hook"], feedback="shorter"))
        self.answer({"hook": ["Vì", "sao?"]})
        await self.step()
        self.assertEqual(self.db.get(key)["script_version"], 2)
        self.assertEqual(self.db.get(key)["status"], WAITING)

    async def test_below_threshold_returns_best_after_two(self):
        key = await self.draft()
        self.answer(patch_text())
        await self.step()
        self.answer({"scenes": BRIEF["scenes"], "facts": BRIEF["facts"]})
        await self.step()
        best = self.final(key, "ROUND_LIMIT")
        self.assertEqual(best["improvement"]["selected_round"], 1)
        self.assertEqual(self.provider._send.await_count, 3)

    async def test_no_gain_stops(self):
        key = await self.draft()
        self.answer({"scenes": BRIEF["scenes"], "facts": BRIEF["facts"]})
        await self.step()
        self.assertEqual(self.final(key, "NO_GAIN")["improvement"]["selected_round"], 0)
        self.assertEqual(self.provider._send.await_count, 2)

    async def test_foreign_scene_keeps_valid_hook(self):
        scene = dict(BRIEF["scenes"][0], narration="You can use this to build your first tool.")
        self.answer(dict(BRIEF, scenes=[scene]))
        key = await self.draft()
        self.answer(patch_text(True))
        await self.step()
        fields = self.provider._send.call_args.args[0]["generationConfig"]["responseJsonSchema"]["properties"]
        self.assertNotIn("hook", fields)
        self.assertEqual(self.final(key, "TARGET_MET")["hook"], BRIEF["hook"])

    async def test_task_limit_avoids_extra_request(self):
        self.settings.maximum = 1
        key = await self.draft()
        self.final(key, "TASK_LIMIT")
        self.provider.preflight.assert_awaited_once()

    async def test_daily_budget_rechecked(self):
        key = await self.draft()
        self.settings.daily = 1
        await self.step()
        self.final(key, "DAILY_LIMIT")
        self.provider._send.assert_awaited_once()

    async def test_billing_failure_no_generation(self):
        key = await self.draft()
        self.provider.preflight.side_effect = Pause("BILLING_UNVERIFIED")
        await self.step()
        self.final(key, "BILLING_UNVERIFIED")
        self.provider._send.assert_awaited_once()

    async def test_provider_quota_keeps_valid_draft(self):
        key = await self.draft()
        self.provider._send.side_effect = Pause("QUOTA")
        await self.step()
        self.final(key, "QUOTA")

    async def test_corrupt_response_no_unbounded_retry(self):
        self.settings.retries = 3
        key = await self.draft()
        self.answer({"scenes": []})
        await self.step()
        self.final(key, "INVALID_RESPONSE")
        self.assertEqual(self.provider._send.await_count, 2)

    async def test_crash_after_reservation(self):
        key = await self.draft()
        with patch("infrastructure.repositories.time.time", return_value=10):
            job = self.db.take()
            self.db.reserve(job, "mock", 10, 6, settings=self.settings)
            self.assertIsNone(self.db.take())
        self.db = Store(self.db.path)
        self.db.setup()
        self.assertFalse(await self.step())
        self.final(key, "UNKNOWN")
        self.provider._send.assert_awaited_once()

    async def test_extra_source_is_retrieved_and_deduplicated(self):
        key = await self.draft()
        other = "https://example.com/new"
        self.search.find.return_value = [URL, other]
        self.http.return_value = (other, "text/plain", QUOTE + " New details.")
        self.answer(patch_text(True))
        await self.step()
        self.assertEqual(self.http.await_count, 2)
        self.assertEqual(self.search.find.await_count, 2)
        context = json.loads(self.provider._send.call_args.args[0]["contents"][0]["parts"][0]["text"])
        self.assertEqual({s["url"] for s in context["evidence"]}, {URL, other})
        self.final(key, "TARGET_MET")

    async def test_failed_search_is_not_replayed(self):
        self.search.find.side_effect = PermissionError()
        key = await self.draft()
        self.answer(patch_text(True))
        await self.step()
        self.search.find.assert_awaited_once()
        self.final(key, "TARGET_MET")

    def test_config_cap(self):
        env = dict(AI_ENABLED="true", GEMINI_MODEL="gemini-mock", GEMINI_API_KEY="dummy")
        self.assertEqual(Settings.read(env).improvement_rounds, 2)
        with self.assertRaises(ValueError):
            Settings.read(dict(env, AI_IMPROVEMENT_ROUNDS="3"))
