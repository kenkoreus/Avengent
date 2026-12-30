"""Offline editorial review, backwards compatibility and quota tests."""

import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

from agents.content.critic import enrich, review
from agents.content.report import markdown
from core.config import Settings
from core.exceptions import InvalidAction
from core.state import WAITING
from infrastructure.worker import sync_one
from integrations.discord.approvals import ApprovalView
from integrations.discord.client import AgentBot
from services.research.extract import extract
from tests.support import BRIEF, QUOTE, URL


def example():
    brief = deepcopy(BRIEF)
    brief.update(
        language="vi",
        target_minutes=1,
        estimated_seconds=60,
        search="SEARCH_FAILED",
        evidence="QUOTES_MATCHED",
        sources=[dict(url=URL, status="OK", excerpt=QUOTE, fetched="2026")],
    )
    return brief


class Quality(unittest.TestCase):
    def test_short_mixed_language_and_metadata(self):
        brief = example()
        brief["target_minutes"] = 5
        brief["tags"].append("Trí tuệ nhân tạo 2024")
        brief["scenes"][0]["narration"] += " This tool lets you build workflows with many different models."
        q, shots = review(brief, year=2026)
        self.assertEqual(q["status"], "NEEDS_REVIEW")
        self.assertLess(q["spoken_seconds"], 60)
        self.assertTrue({"language", "duration", "metadata", "diversity", "visual"} <= q["deductions"].keys())
        self.assertEqual(q["score"], 100 - sum(q["deductions"].values()))
        self.assertEqual(q["claims"][0]["status"], "QUOTE_MATCH")
        self.assertEqual(q["claims"][1]["status"], "CHECK_MEANING")
        self.assertEqual(shots[-1]["end"], q["planned_seconds"])

    def test_claim_checks_and_language_scope(self):
        brief = example()
        brief["language"] = "English"
        brief["scenes"][0]["narration"] = "This always improves the results by 90%."
        q, _ = review(brief)
        self.assertIn("claim", q["deductions"])
        self.assertNotIn("language", q["deductions"])
        brief["sources"][0]["status"] = "FAILED"
        q, _ = review(brief)
        self.assertEqual(q["claims"][0]["status"], "NO_SOURCE")
        self.assertEqual(q["cited_hosts"], 0)

    def test_shots_are_contiguous_and_preserve_words(self):
        brief = example()
        second = "https://example.com/book"
        brief["sources"].append(dict(brief["sources"][0], url=second))
        brief["facts"].append(dict(brief["facts"][0], url=second))
        scene = brief["scenes"][0]
        scene.update(
            visual="Lá cây | Ánh sáng | Rễ cây | Toàn cảnh",
            seconds=58,
            narration=" ".join([QUOTE] * 10),
            citations=[URL, second],
        )
        result = enrich(brief)
        self.assertEqual(result["quality"]["score"], 100)
        self.assertEqual(result["quality"]["status"], "READY_FOR_REVIEW")
        shots = result["storyboard"]
        self.assertEqual(len(shots), 5)
        self.assertEqual(" ".join(s["narration"] for s in shots[1:]), scene["narration"])
        self.assertTrue(all(a["end"] == b["start"] for a, b in zip(shots, shots[1:])))
        self.assertEqual(shots[0]["start"], 0)
        self.assertIn(second, markdown(result, "AVG-TEST", 1))

    def test_research_preserves_contiguous_passage(self):
        text = "intro " * 250 + "solar leaf energy " * 100 + "end " * 200
        title, excerpt = extract(
            "text/html", f"<title>Demo</title><header>skip</header><main>{text}</main>", "solar leaf"
        )
        self.assertEqual(title, "Demo")
        self.assertIn(excerpt, text)
        self.assertIn("solar", excerpt)
        self.assertLessEqual(len(excerpt), 1100)


class ReviewCommand(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.bot = AgentBot(1, 2, Path(temp.name) / "local.db", Settings("gemini-3.1-flash-lite", "dummy", maximum=1))
        self.db = self.bot.store
        self.db.setup()
        self.key = self.db.create(2, "topic", "", {}, 4)
        self.db.researched(
            self.db.take("langgraph"), [dict(example()["sources"][0], title="Title")], "DISABLED"
        )
        job = self.db.take("langgraph")
        call = self.db.reserve(job, "mock", 10, 1)
        self.db.complete(job, result=example(), call=call)
        self.i = SimpleNamespace(
            client=self.bot,
            user=SimpleNamespace(id=2),
            guild_id=1,
            response=AsyncMock(),
            edit_original_response=AsyncMock(),
            followup=AsyncMock(),
        )

    async def test_legacy_review_is_private_and_read_only(self):
        original = self.db.get(self.key)["script"]
        command = self.bot.tree.get_command("quality", guild=self.bot.guild)
        await command.callback(self.i, self.key.lower(), 1)
        self.i.response.defer.assert_awaited_once_with(ephemeral=True)
        args = self.i.edit_original_response.call_args.kwargs
        self.assertIn("NEEDS_REVIEW", args["content"])
        files = args["attachments"]
        self.assertEqual(files[0].fp.read().decode(), original)
        self.assertIn(QUOTE, files[1].fp.read().decode())
        self.assertEqual(self.db.get(self.key)["script"], original)
        self.assertIsNone(self.db.take())
        with self.db.connection() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM calls").fetchone()[0], 1)
        with self.assertRaises(InvalidAction):
            self.db.review_copy(self.key, 3)

    async def test_nonadmin_rejected(self):
        self.i.user.id = 99
        command = self.bot.tree.get_command("quality", guild=self.bot.guild)
        await command.callback(self.i, self.key)
        self.i.edit_original_response.assert_not_awaited()
        self.i.response.send_message.assert_awaited_once()

    async def test_quota_does_not_discard_review(self):
        view = ApprovalView(self.key, 1)
        with self.assertRaises(InvalidAction):
            await view.decide(self.i, "revise", {"sections": ["hook"], "feedback": "shorter"})
        self.assertEqual(self.db.get(self.key)["status"], WAITING)
        self.assertTrue(all(not b.disabled for b in view.children))
        self.assertIsNone(self.db.take())
        self.assertTrue(await sync_one(self.db))
        self.assertEqual(self.db.claim()["version"], 1)
