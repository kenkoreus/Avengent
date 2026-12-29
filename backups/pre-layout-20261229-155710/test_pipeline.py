"""Offline Sprint 2 acceptance tests. Run this file directly for the mock demo."""
import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from bot import AgentBot, deliver_one
from generation import Gemini, Pause, Settings, ValidationError, billing_check, parse, request
from pipeline import process
from research import Pinned, checked, fetch, research, references, attachment_text
from storage import InvalidAction, Store, WAITING

URL = "https://example.org/article"
QUOTE = "Ánh sáng mặt trời cung cấp năng lượng cho quá trình quang hợp ở cây xanh."
BRIEF = dict(titles=["Cây xanh", "Năng lượng", "Ánh sáng"], audience="Học sinh",
             objective="Giải thích quang hợp", hook="Cây lấy năng lượng từ đâu?",
             scenes=[dict(seconds=60, narration=QUOTE, visual="Minh họa lá cây", citations=[URL])],
             facts=[dict(quote=QUOTE, url=URL)], needs_verification=[], thumbnail="Lá cây",
             description="Tìm hiểu quang hợp", tags=["cây"], checklist=["Đối chiếu nguồn"])


def response(data, status=200):
    result = AsyncMock()
    result.__aenter__.return_value = result
    result.json.return_value = data
    result.status = status
    return result


class PipelineFixture(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.settings = Settings("gemini-mock", "dummy", retries=0, improvement_rounds=0)
        self.bot = AgentBot(1, 2, Path(directory.name) / "demo.db", self.settings)
        self.db = self.bot.store
        self.db.setup()
        self.provider = Gemini(self.settings)
        self.provider.preflight = AsyncMock()
        self.provider._send = AsyncMock()
        self.provider._send.return_value = (json.dumps(BRIEF), 100, 80)
        self.search = AsyncMock()
        self.search.name = "WIKIPEDIA"
        self.search.find.return_value = [URL]
        mock = patch("research.fetch", new_callable=AsyncMock)
        self.http = mock.start()
        self.addCleanup(mock.stop)
        self.http.return_value = (URL, "text/html", "<title>Leaf</title><script>bad</script><p>" + QUOTE + "</p>")
        self.interaction = SimpleNamespace(user=SimpleNamespace(id=2), guild_id=1, client=self.bot,
                                           channel_id=4, response=AsyncMock(), followup=AsyncMock(),
                                           edit_original_response=AsyncMock())

    async def create(self):
        command = self.bot.tree.get_command("create-video", guild=self.bot.guild)
        await command.callback(self.interaction, "Quang hợp", references=URL, duration=1)
        self.interaction.response.defer.assert_awaited()
        key = self.db.recent()[0]["task_id"]
        self.assertEqual(self.db.get(key)["status"], "NEW")
        return key

    async def step(self):
        return await process(self.db, self.settings, self.provider, self.search)

    async def draft(self):
        key = await self.create()
        await self.step()
        self.assertEqual(self.db.get(key)["status"], "SCRIPT_DRAFTING")
        await self.step()
        return key


class Pipeline(PipelineFixture):
    async def test_demo(self):
        key = await self.draft()
        self.assertEqual(self.db.get(key)["status"], WAITING)
        self.http.assert_awaited_once()
        channel = SimpleNamespace(send=AsyncMock(return_value=SimpleNamespace(id=11)))
        self.bot.get_partial_messageable = Mock(return_value=channel)
        await deliver_one(self.db, self.bot.send_approval)
        kwargs = channel.send.call_args.kwargs
        brief = json.load(kwargs["files"][0].fp)
        self.assertTrue(kwargs["files"][1].filename.endswith(".md"))
        self.assertIn("Kế hoạch quay", kwargs["files"][1].fp.read().decode())
        self.assertEqual(brief["facts"], BRIEF["facts"])
        self.assertEqual(brief["sources"][0]["excerpt"], QUOTE)
        self.assertEqual(brief["search"], "WIKIPEDIA_COMPLETED")
        await kwargs["view"].children[0].callback(self.interaction)
        self.assertEqual(self.db.get(key)["status"], "SCRIPT_APPROVED")
        self.assertFalse(await self.step())
        if __name__ == "__main__":
            print("MOCK", key, "->", brief["search"], "->", brief["evidence"],
                  "->", kwargs["files"][0].filename, "-> SCRIPT_APPROVED")

    async def test_revision_modal(self):
        key = await self.draft()
        from bot import ApprovalView
        view = ApprovalView(key, 1)
        await view.children[1].callback(self.interaction)
        modal = self.interaction.response.send_modal.call_args.args[0]
        modal.sections._value = "hook"
        modal.feedback._value = "Shorter"
        await modal.on_submit(self.interaction)
        self.provider._send.return_value = ('{"hook":"Why?"}', 40, 8)
        await self.step()
        with self.db.connection() as db:
            versions = [json.loads(r[0]) for r in db.execute("SELECT script FROM script_versions ORDER BY version")]
        self.assertEqual(len(versions), 2)
        self.assertEqual(versions[0]["hook"], BRIEF["hook"])
        for field in BRIEF:
            self.assertEqual(versions[1][field], "Why?" if field == "hook" else versions[0][field])
        self.assertEqual(versions[1]["storyboard"][0]["narration"], "Why?")
        self.search.find.assert_awaited_once()

    async def test_ssrf(self):
        for url in ("http://localhost", "https://127.0.0.1", "http://10.0.0.1", "http://[::1]",
                    "http://169.254.169.254", "http://127.1", "http://2130706433", "ftp://example.org",
                    "http://a:b@example.org", "http://example.org:8000", "https://192.168.0.1"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                checked(url)
        with patch("asyncio.BaseEventLoop.getaddrinfo", new=AsyncMock(
                return_value=[(2, 1, 6, "", ("192.168.0.1", 80))])):
            with self.assertRaises(ValueError):
                await Pinned().resolve("example.org", 80)
        redirect = response({}, 302)
        redirect.headers = {"Location": "http://127.0.0.1/"}
        with patch("aiohttp.ClientSession.get", return_value=redirect) as get:
            with self.assertRaises(ValueError):
                await fetch(URL)
            get.assert_called_once()
        self.assertEqual(references(URL + " " + URL + "#x"), [URL])

    async def test_attachment(self):
        file = SimpleNamespace(filename="example.txt", size=90, url="https://cdn.discordapp.com/file")
        self.http.return_value = (file.url, "text/plain", QUOTE)
        self.assertEqual(await attachment_text(file), QUOTE)
        file.size = 18000
        with self.assertRaises(InvalidAction):
            await attachment_text(file)

    async def test_research_failure(self):
        self.search.find.side_effect = TimeoutError()
        self.http.side_effect = OSError()
        key = await self.create()
        await self.step()
        self.assertEqual(self.db.get(key)["status"], "PAUSED")
        self.assertEqual(self.db.job_info(key)["reason"], "RESEARCH_INSUFFICIENT")
        self.assertEqual(self.db.job_info(key)["search"], "SEARCH_FAILED")
        self.provider.preflight.assert_not_awaited()
        channel = SimpleNamespace(send=AsyncMock())
        self.bot.get_partial_messageable = Mock(return_value=channel)
        await self.bot.send_pause_notice()
        await self.bot.send_pause_notice()
        channel.send.assert_awaited_once()
        self.assertIn("RESEARCH_INSUFFICIENT", channel.send.call_args.args[0])

    async def test_uncited_draft(self):
        scene = dict(BRIEF["scenes"][0], citations=[])
        self.provider._send.return_value = (json.dumps(dict(BRIEF, scenes=[scene], facts=[])), 1, 2)
        key = await self.draft()
        self.assertEqual(self.db.job_info(key)["reason"], "RESEARCH_INSUFFICIENT")
        self.assertIsNone(self.db.claim())

    async def test_missing_adc(self):
        self.provider.preflight = Gemini(self.settings).preflight
        with patch.dict("os.environ", APPDATA=str(self.db.path.parent), clear=True), self.assertLogs() as logs:
            key = await self.draft()
        self.assertIn("FileNotFoundError", str(logs.output))
        self.assertEqual(self.db.job_info(key)["reason"], "BILLING_UNVERIFIED")
        self.provider._send.assert_not_awaited()
        with self.db.connection() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM calls").fetchone()[0], 0)

    async def test_legacy_resume(self):
        key = await self.create()
        with self.db.connection(True) as db:
            db.execute("UPDATE tasks SET status='PAUSED'")
            db.execute("""UPDATE jobs SET phase='SCRIPT_DRAFTING',reason='BILLING_UNVERIFIED',
                          due=NULL, search='SEARCH_FAILED'""")
            db.execute("INSERT INTO sources VALUES(?,?,'','old','','FAILED')", (key, URL))
        self.search.find.side_effect = OSError()
        self.db.resume(key)
        with self.assertRaises(InvalidAction):
            self.db.resume(key)
        await self.step()
        self.assertEqual(self.db.get(key)["status"], "SCRIPT_DRAFTING")
        await self.step()
        self.assertEqual(len(self.db.recent()), 1)
        brief = json.loads(self.db.get(key)["script"])
        self.assertEqual(brief["search"], "SEARCH_FAILED")
        self.assertEqual(brief["sources"][0]["status"], "OK")
        self.assertNotIn("tools", self.provider._send.call_args.args[0])

    async def test_malformed_retry(self):
        self.settings.retries = 1
        self.provider._send.side_effect = [("{}", 1, 1), ("bad", 2, 1)]
        key = await self.draft()
        self.assertEqual(self.db.get(key)["status"], "RETRY_PENDING")
        with self.db.connection(True) as db:
            db.execute("UPDATE jobs SET due=0")
        await self.step()
        self.assertEqual(self.db.get(key)["status"], "PAUSED")
        self.assertIsNone(self.db.claim())

    async def test_forged_citation(self):
        for fact in (dict(url=URL, quote="A fabricated quote with no support"), dict(url=URL+"2", quote=QUOTE)):
            self.provider._send.return_value = (json.dumps(dict(BRIEF, facts=[fact])), 2, 2)
            key = await self.draft()
            self.assertEqual(self.db.job_info(key)["reason"], "INVALID_RESPONSE")
            self.assertIsNone(self.db.claim())

    async def test_quota(self):
        del self.provider._send
        with patch("aiohttp.ClientSession.post", return_value=response({}, 429)):
            key = await self.draft()
        self.assertEqual(self.db.job_info(key)["reason"], "QUOTA")
        self.assertFalse(await self.step())
        self.db.resume(key)
        self.assertEqual(self.db.get(key)["status"], "RETRY_PENDING")

    async def test_daily_limit(self):
        self.settings.daily = 1
        await self.draft()
        key = await self.draft()
        self.assertEqual(self.db.job_info(key)["reason"], "DAILY_LIMIT")
        self.provider._send.assert_awaited_once()

    async def test_no_billing(self):
        with patch.dict("os.environ", clear=True):
            await self.check_billing_states()

    async def check_billing_states(self):
        session = Mock()
        session.post.return_value = response({"access_token": "dummy"})
        credentials = dict(type="authorized_user", client_id="dummy", client_secret="dummy", refresh_token="dummy")
        for status in ({}, {"billingEnabled": True}, {"billingEnabled": False}):
            session.get.side_effect = [response(dict(parent="projects/123/locations/global", name="projects/123/locations/global/keys/key")),
                                       response(dict(status, projectId="example", name="projects/example/billingInfo"))]
            if status.get("billingEnabled") is False:
                await billing_check(session, "dummy", credentials)
            else:
                with self.assertRaises(Pause):
                    await billing_check(session, "dummy", credentials)

    async def test_task_budget_and_input(self):
        self.settings.input_limit = 10
        key = await self.draft()
        self.assertEqual(self.db.job_info(key)["reason"], "INPUT_LIMIT")
        self.provider._send.assert_not_awaited()
        self.settings.input_limit = 32000
        self.settings.maximum = 1
        self.db.resume(key)
        await self.step()
        self.db.decide(key, 1, 2, "revise", dict(sections=["hook"], feedback="shorter"))
        await self.step()
        self.assertEqual(self.db.job_info(key)["reason"], "TASK_LIMIT")
        self.provider._send.assert_awaited_once()

    async def test_gemini_adapter(self):
        del self.provider._send
        data = {"candidates": [{"content": {"parts": [{"text": json.dumps(BRIEF)}]}}],
                "usageMetadata": {"promptTokenCount": 20, "candidatesTokenCount": 15, "thoughtsTokenCount": 5}}
        with patch("aiohttp.ClientSession.post", return_value=response(data)) as post:
            key = await self.draft()
        self.assertEqual(self.db.get(key)["status"], WAITING)
        self.assertIn("gemini-mock:generateContent", post.call_args.args[0])
        self.assertIn("responseJsonSchema", post.call_args.kwargs["json"]["generationConfig"])
        with self.db.connection() as db:
            self.assertEqual(tuple(db.execute("SELECT input_tokens,output_tokens FROM calls").fetchone()), (20,20))

    async def test_request_deadline_and_uncertain_delivery(self):
        self.assertEqual(self.settings.timeout_seconds, 90)
        self.settings.timeout_seconds = 100
        self.settings.retries = 2
        del self.provider._send
        with patch("generation.aiohttp.ClientSession") as session:
            client = session.return_value.__aenter__.return_value
            client.post = Mock(return_value=AsyncMock())

            async def timeout_after_send():
                self.assertEqual(session.call_args.kwargs["timeout"].total, 100)
                trace = session.call_args.kwargs["trace_configs"][0]
                await trace.on_connection_create_start[0](None, None, None)
                await trace.on_request_chunk_sent[0](None, None, None)
                raise TimeoutError()
            client.post.return_value.__aenter__.side_effect = timeout_after_send
            with self.assertLogs(level="INFO") as logs:
                key = await self.draft()
        event = json.loads(logs.records[-1].getMessage())
        self.assertEqual(event["stage"], "gemini_wait_headers")
        self.assertEqual(event["gemini_timeout_seconds"], 100)
        self.assertFalse(event["retry_scheduled"])
        self.assertEqual(self.db.job_info(key)["reason"], "UNKNOWN")
        self.assertFalse(await self.step())
        self.db.resume(key)
        self.assertEqual(self.db.take()["phase"], "SCRIPT_DRAFTING")

    def test_timeout_bounds(self):
        env = dict(AI_ENABLED="true", GEMINI_MODEL="gemini-mock", GEMINI_API_KEY="dummy")
        self.assertEqual(Settings.read(env).timeout_seconds, 90)
        for bad in ("0", "101", "invalid"):
            with self.assertRaises(ValueError):
                Settings.read(dict(env, GEMINI_TIMEOUT_SECONDS=bad))

    async def test_ambiguous_timeout(self):
        self.settings.retries = 2
        self.provider._send.side_effect = TimeoutError()
        key = await self.draft()
        self.assertEqual(self.db.job_info(key)["reason"], "UNKNOWN")
        self.assertFalse(await self.step())

    async def test_invalid_json_diagnostics(self):
        del self.provider._send
        data = {"candidates": [{"finishReason": "MAX_TOKENS",
                 "content": {"parts": [{"text": '{"hook":"private material'}]}}]}
        with self.assertLogs(level="INFO") as logs, patch("aiohttp.ClientSession.post", return_value=response(data)):
            key = await self.draft()
        event = json.loads(logs.records[-1].getMessage())
        self.assertEqual(event["status"], "INVALID_RESPONSE")
        self.assertEqual(event["stage"], "script_json")
        self.assertEqual(event["error_type"], "JSONDecodeError")
        self.assertEqual(event["http_status"], 200)
        self.assertEqual(event["finish_reason"], "MAX_TOKENS")
        self.assertNotIn("private material", str(logs.output))
        self.assertEqual(self.db.get(key)["script_version"], 0)

    async def test_revision_validation_retry_timeout_and_recovery(self):
        key = await self.draft()
        self.settings.retries = 1
        fields = ["hook", "scenes", "facts"]
        self.db.decide(key, 1, 2, "revise", dict(sections=fields, feedback="private feedback"))
        revision = {k: BRIEF[k] for k in fields}
        invalid = dict(revision, scenes=[dict(BRIEF["scenes"][0], seconds="private value")])
        self.provider._send.side_effect = [(json.dumps(invalid), 10, 9), TimeoutError("private timeout")]
        with self.assertLogs(level="INFO") as logs:
            await self.step()
            with self.db.connection(True) as db:
                db.execute("UPDATE jobs SET due=0 WHERE task_id=?", (key,))
            await self.step()
        first, second = [json.loads(r.getMessage()) for r in logs.records if r.name == "root"]
        self.assertEqual(first["validation_path"], "$.scenes[0].seconds")
        self.assertEqual(first["stage"], "script_validation")
        self.assertTrue(first["retry_scheduled"])
        self.assertEqual(second["attempt"], 2)
        self.assertEqual(second["status"], "UNKNOWN")
        self.assertEqual(second["stage"], "gemini_request")
        self.assertEqual(second["error_type"], "TimeoutError")
        self.assertIsNone(second["http_status"])
        self.assertFalse(second["retry_scheduled"])
        self.assertNotIn("private", str(logs.output))
        self.assertFalse(await self.step())
        self.assertEqual(self.db.get(key)["script_version"], 1)
        self.assertIsNone(self.db.claim())
        self.db.resume(key)
        with self.assertRaises(InvalidAction):
            self.db.resume(key)
        self.provider._send.side_effect = None
        self.provider._send.return_value = (json.dumps(revision), 10, 9)
        await self.step()
        self.assertEqual(self.db.claim()["version"], 2)
        self.assertIsNone(self.db.claim())
        with self.db.connection() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM script_versions").fetchone()[0], 2)
            self.assertEqual(db.execute("SELECT count(*) FROM calls").fetchone()[0], 4)

    async def test_revision_constrains_hook_and_urls(self):
        key = await self.draft()
        fields = ["hook", "scenes", "facts"]
        self.db.decide(key, 1, 2, "revise", dict(sections=fields, feedback="Shorter"))
        revision = {k: BRIEF[k] for k in fields}
        revision["hook"] = ["Why", "now?"]
        self.provider._send.return_value = (json.dumps(revision), 10, 9)
        await self.step()
        schema = self.provider._send.call_args.args[0]["generationConfig"]["responseJsonSchema"]["properties"]
        self.assertEqual(set(schema), set(fields))
        self.assertEqual(schema["hook"]["maxItems"], 30)
        self.assertEqual(schema["facts"]["items"]["properties"]["url"]["enum"], [URL])
        self.assertEqual(schema["scenes"]["items"]["properties"]["citations"]["items"]["enum"], [URL])
        row = self.db.get(key)
        self.assertEqual(row["script_version"], 2)
        self.assertEqual(json.loads(row["script"])["hook"], "Why now?")

    async def test_reject_invalid_hook_and_unknown_url(self):
        await self.create()
        await self.step()
        job = self.db.take()
        bad_url = "https://example.org/"
        job["sources"].append(dict(url=bad_url, status="FAILED", excerpt=""))
        job["options"]["urls"].append(bad_url)
        payload = request(job, self.settings)
        context = json.loads(payload["contents"][0]["parts"][0]["text"])
        self.assertEqual(context["materials"]["urls"], [URL])
        for patch, path, rule in [
            (dict(hook=["a"] * 31), "$.hook", "word_limit"),
            (dict(hook=["a b"] * 16), "$.hook", "word_limit"),
            (dict(facts=[dict(url=bad_url, quote=QUOTE)]), "$.facts[0].url", "unknown_source"),
        ]:
            with self.assertRaises(ValidationError) as failure:
                parse(job, payload, json.dumps(dict(BRIEF, **patch)))
            self.assertEqual((failure.exception.path, failure.exception.rule), (path, rule))
        parsed = parse(job, payload, json.dumps(dict(BRIEF, hook=["a"] * 30)))
        self.assertEqual(len(parsed["hook"].split()), 30)

    async def test_citation_before_newline(self):
        text = json.dumps(dict(BRIEF, description=URL + "\nMore details"))
        self.provider._send.return_value = (text, 10, 9)
        key = await self.draft()
        self.assertEqual(self.db.get(key)["status"], WAITING)

    async def test_status_during_slow_gemini_revision(self):
        key = await self.draft()
        self.db.decide(key, 1, 2, "revise", dict(sections=["hook"], feedback="Shorter"))
        del self.provider._send
        started = asyncio.Event()

        async def slow_body():
            started.set()
            await asyncio.sleep(3.2)
            return {"candidates": [{"content": {"parts": [{"text": '{"hook":"Why?"}'}]}}]}

        http = response({})
        http.json.side_effect = slow_body
        command = self.bot.tree.get_command("status", guild=self.bot.guild)
        interactions = [SimpleNamespace(client=self.bot, user=self.interaction.user, guild_id=1,
                                        response=AsyncMock(), edit_original_response=AsyncMock()) for _ in range(2)]
        with patch("aiohttp.ClientSession.post", return_value=http):
            worker = asyncio.create_task(self.step())
            try:
                await asyncio.wait_for(started.wait(), 2)
                await asyncio.wait_for(asyncio.gather(*(command.callback(i, key.lower())
                                                        for i in interactions)), 2)
                self.assertFalse(worker.done())
                for i in interactions:
                    i.response.defer.assert_awaited_once_with(ephemeral=True)
                    self.assertIn("SCRIPT_DRAFTING", i.edit_original_response.call_args.kwargs["content"])
            finally:
                await worker
        self.assertEqual(self.db.get(key)["script_version"], 2)

    async def test_restart(self):
        key = await self.create()
        with patch("storage.time.time", return_value=1):
            old = self.db.take()
            self.assertIsNone(self.db.take())
        self.db = Store(self.db.path)
        self.db.setup()
        await self.step()
        with self.assertRaises(InvalidAction):
            self.db.researched(old, [], "DISABLED")
        with patch("storage.time.time", return_value=2):
            job = self.db.take()
            self.db.reserve(job, "mock", 10, 2)
        self.assertFalse(await self.step())
        self.assertEqual(self.db.job_info(key)["reason"], "UNKNOWN")
        self.provider._send.assert_not_awaited()


if __name__ == "__main__":
    unittest.main(defaultTest="Pipeline.test_demo")

