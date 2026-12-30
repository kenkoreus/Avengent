import json

from agents.content.critic import enrich
from agents.content.report import markdown
from services.memory.notes import manage
from services.research.evidence import conflicts, index_sources
from services.research.sources import Crossref, Wikipedia, research
from tests.support import QUOTE, URL, PipelineFixture
from tests.unit.test_quality import example


class ResearchSprint(PipelineFixture):
    async def test_retry_rotates_discovery_with_two_url_budget(self):
        job = dict(topic="test", options=dict(urls=[], language="vi"), phase="RESEARCHING", attempts=1)
        self.search.find.return_value = [URL, URL + "/2", URL + "/3"]
        await research(job, self.search)
        self.assertEqual([c.args[0] for c in self.http.await_args_list], [URL + "/2", URL + "/3"])

    async def test_oversize_is_not_network_failure(self):
        from agents.content.researcher import collect
        from services.research.http import SourceTooLarge

        self.http.side_effect = SourceTooLarge("Size")
        job = dict(topic="test", options=dict(urls=[URL], language="vi"), attempts=0)
        rows, _ = await collect(job, None, 2)
        self.assertEqual(rows[0]["status"], "TOO_LARGE")

    async def test_partial_discovery(self):
        doi = "https://doi.org/10.1234/demo"
        self.http.side_effect = [
            ValueError("HTTP"),
            (
                "api",
                "application/json",
                json.dumps({"message": {"items": [{"DOI": "../bad"}, {"DOI": "10.1234/demo"}]}}),
            ),
            (URL, "text/plain", QUOTE),
        ]
        job = dict(topic="test", options=dict(urls=[], language="vi"))
        rows, status = await research(job, (Wikipedia(), Crossref()))
        self.assertEqual(status, "CROSSREF_COMPLETED_PARTIAL")
        self.assertEqual(rows[0]["url"], URL)
        self.assertEqual(rows[0]["status"], "OK")
        self.http.assert_awaited_with(doi)

    async def test_metadata_is_not_evidence(self):
        self.http.side_effect = [
            ("api", "application/json", '{"message":{"items":[{"DOI":"10.1234/test"}]}}'),
            ValueError("HTTP"),
        ]
        rows, status = await research(dict(topic="test", options=dict(urls=[], language="vi")), Crossref())
        self.assertEqual(rows[0]["status"], "FAILED")
        self.assertFalse(rows[0]["excerpt"])

    async def test_explicit_lesson_is_not_evidence(self):
        from agents.growth.analytics import analytics
        from services.memory.notes import LESSONS

        keys = []
        for retention in (40, 70):
            key = self.db.create(2, "PRIVATE_TOPIC", "")
            self.db.submit(key, 2, "script", 2)
            self.db.decide(key, 1, 2, "approve")
            analytics(self.db, 1, 2, "record", key, views=76543, minutes=90, retention=retention)
            keys.append(key)
        key = keys[0]
        manage(self.db, 1, 2, "save", key, "PRIVATE_TASK_NOTE")
        manage(self.db, 1, 2, "save", "STYLE", "PRIVATE_STYLE")
        draft = analytics(self.db, 1, 2, "suggest", key)
        analytics(self.db, 1, 2, "approve", key, confirm=draft.split("`")[1])
        cmd = self.bot.tree.get_command("create-video", guild=self.bot.guild)
        await cmd.callback(self.interaction, "topic", references=URL, learn_from=key)
        await self.step()
        await self.step()
        payload = self.provider._send.await_args.args[0]
        context = json.loads(payload["contents"][0]["parts"][0]["text"])
        self.assertEqual(context["editorial_preferences"], {"LESSON": LESSONS["hook"]})
        self.assertNotIn(LESSONS["hook"], str(context["evidence"]))
        for private in ("PRIVATE_TOPIC", "PRIVATE_TASK_NOTE", "PRIVATE_STYLE", "76543", key):
            self.assertNotIn(private, str(payload))

    async def test_memory_opt_in(self):
        manage(self.db, 1, 2, "save", "style", "PRIVATE_STYLE")
        manage(self.db, 2, 2, "save", "profile", "OTHER_GUILD")
        await self.draft()
        self.assertNotIn("PRIVATE_STYLE", str(self.provider._send.await_args))
        cmd = self.bot.tree.get_command("create-video", guild=self.bot.guild)
        await cmd.callback(self.interaction, "topic", references=URL, use_memory=True)
        await self.step()
        await self.step()
        payload = self.provider._send.await_args.args[0]
        context = json.loads(payload["contents"][0]["parts"][0]["text"])
        self.assertEqual(context["editorial_preferences"], {"STYLE": "PRIVATE_STYLE"})
        self.assertNotIn("PRIVATE_STYLE", str(context["evidence"]))
        self.assertNotIn("OTHER_GUILD", str(payload))

    def test_conflicting_sources(self):
        brief = example()
        other = "https://vi.wikipedia.org/wiki/Test"
        brief["sources"].append(
            dict(brief["sources"][0], url=other, excerpt=QUOTE.replace("cung cấp", "không cung cấp"))
        )
        brief = enrich(brief)
        claim = brief["quality"]["claims"][0]
        self.assertEqual(claim["status"], "POSSIBLE_CONFLICT")
        self.assertIn(other, claim["conflicts"])
        self.assertIn("claim", brief["quality"]["deductions"])
        self.assertIn("nguồn tổng hợp", markdown(brief, "demo", 1))

    def test_source_pair_without_literal_narration(self):
        brief = example()
        brief["scenes"][0]["narration"] = "Cây cần ánh sáng."
        brief["sources"].append(
            dict(
                brief["sources"][0],
                url="https://example.net/",
                excerpt=QUOTE.replace("cung cấp", "không cung cấp"),
            )
        )
        result = enrich(brief)
        self.assertIn("open", result["quality"]["deductions"])
        self.assertIn("Cần so sánh phủ định", markdown(result, "demo", 1))

    async def test_deleted_preference(self):
        manage(self.db, 1, 2, "save", "profile", "PRIVATE_PROFILE")
        cmd = self.bot.tree.get_command("create-video", guild=self.bot.guild)
        await cmd.callback(self.interaction, "topic", references=URL, use_memory=True)
        await self.step()
        manage(self.db, 1, 2, "delete", "profile")
        await self.step()
        payload = self.provider._send.await_args.args[0]
        self.assertNotIn("PRIVATE_PROFILE", str(payload))
        self.assertNotIn("editorial_preferences", payload["contents"][0]["parts"][0]["text"])

    def test_numeric_context(self):
        index, _ = index_sources({URL: "Doanh thu công ty tăng 25%."})
        self.assertEqual(conflicts("Doanh thu công ty giảm 20%.", index)[URL], ["chiều thay đổi", "số liệu"])
        self.assertFalse(conflicts("Lợi nhuận công ty giảm 20%.", index))
