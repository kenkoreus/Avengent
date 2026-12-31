import asyncio
import json
import multiprocessing
import secrets
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

from aiohttp.test_utils import make_mocked_request

from agents.production.artifacts import AGENT_ID
from core.exceptions import InvalidAction
from infrastructure.api_access import Access
from infrastructure.repositories import Store
from integrations.api.server import create_app


def discord_decision(path, key, gate, ready, outcome):
    store = Store(path)
    ready.set()
    if not gate.wait(20):
        return
    try:
        store.decide(key, 1, 123, "approve", voice=True)
        outcome.put(200)
    except InvalidAction:
        outcome.put(409)


class ApiTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.db = Store(Path(temp.name) / "test.sqlite3")
        self.db.setup()
        self.key = self.db.create(123, "Topic", "PRIVATE INSTRUCTIONS")
        self.db.submit(self.key, 123, "Private draft", 321)
        self.access = Access(self.db.path)
        self.admin, self.viewer = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        self.actor = self.access.grant(self.admin, AGENT_ID, "admin", 1)
        self.access.grant(self.viewer, AGENT_ID, "viewer", 1)
        self.projects = Path(temp.name) / "projects"
        self.app = create_app(self.db, self.access, projects=self.projects)
        self.app.freeze()
        self.path = "/v1/agents/" + AGENT_ID + "/tasks/" + self.key
        self.vote = dict(version=1, action="approve")

    async def request(self, token, path=None, body=None, *, post=False):
        headers = {"Content-Type": "application/json"}
        if token:
            headers["Authorization"] = "Bearer " + token
        route = path or self.path
        payload = Mock(readany=AsyncMock())
        payload.readany.side_effect = [json.dumps(body).encode(), b""]
        request = make_mocked_request(
            "GET" if body is None and not post else "POST",
            route if body is None else route + "/decision",
            headers=headers,
            app=self.app,
            payload=payload,
        )
        self.http_writer = request.writer
        return await self.app._handle(request)

    async def test_missing_and_expired(self):
        for value in (None, "invalid", secrets.token_urlsafe(32)):
            self.assertEqual((await self.request(value)).status, 401)
        with patch("infrastructure.api_access.time.time", return_value=9999999999):
            self.assertEqual((await self.request(self.admin)).status, 401)

    async def test_scope_and_revocation(self):
        self.access.grant(self.viewer, "other", "admin", 2)
        self.assertEqual((await self.request(self.viewer)).status, 403)
        self.assertEqual((await self.request(self.viewer, body=self.vote)).status, 403)
        self.assertEqual((await self.request(self.admin, self.path.replace(AGENT_ID, "other"))).status, 404)
        result = await self.request(self.viewer, "/v1/agents")
        self.assertEqual(json.loads(result.text)[0]["role"], "viewer")
        self.access.revoke(self.actor, AGENT_ID)
        self.assertEqual((await self.request(self.admin, body=self.vote)).status, 401)
        self.assertEqual(self.db.get(self.key)["status"], "WAITING_SCRIPT_APPROVAL")

    async def test_admin_projection_and_logs(self):
        response = await self.request(self.admin)
        self.assertEqual(json.loads(response.text)["script"], "Private draft")
        self.assertNotIn("PRIVATE INSTRUCTIONS", response.text)
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        recent = await self.request(self.admin, self.path.rsplit("/", 1)[0])
        self.assertNotIn("Private draft", recent.text)
        with self.assertLogs(level="INFO") as captured:
            for invalid in (
                dict(version=True),
                dict(actor=123),
                dict(action="publish"),
                dict(action="revise", sections=["unknown"], feedback="hidden"),
            ):
                self.assertEqual((await self.request(self.admin, body=self.vote | invalid)).status, 400)
        self.assertNotIn(self.admin, str(captured.output))
        self.assertNotIn("hidden", str(captured.output))

    async def test_revision_and_stale_decision(self):
        revision = dict(version=1, action="revise", sections=["hook"], feedback="Shorter")
        self.assertEqual((await self.request(self.admin, body=revision)).status, 200)
        self.db.submit(self.key, 123, "New draft", 321)
        self.assertEqual((await self.request(self.admin, body=self.vote)).status, 409)
        self.assertEqual((await self.request(self.admin, body=dict(version=2, action="reject"))).status, 200)
        with self.db.connection() as db:
            self.assertEqual(
                db.execute("SELECT actor_id FROM events WHERE action='reject'").fetchone()[0], -self.actor
            )
            self.assertEqual(db.execute("SELECT COUNT(*) FROM script_versions").fetchone()[0], 2)

    async def test_approve_once(self):
        self.assertEqual((await self.request(self.admin, body=self.vote)).status, 200)
        self.assertEqual((await self.request(self.admin, body=self.vote)).status, 409)
        self.assertEqual(self.db.get(self.key)["status"], "SCRIPT_APPROVED")

    async def test_concurrent_discord_and_api(self):
        ctx = multiprocessing.get_context("spawn")
        gate, ready, outcome = ctx.Event(), ctx.Event(), ctx.Queue()
        proc = ctx.Process(target=discord_decision, args=(self.db.path, self.key, gate, ready, outcome))
        proc.start()
        try:
            self.assertTrue(await asyncio.to_thread(ready.wait, 20))
            decide = self.db.decide

            def race(*args, **kwargs):
                gate.set()
                return decide(*args, **kwargs)

            with patch.object(self.db, "decide", side_effect=race):
                response = await self.request(self.admin, body=self.vote)
            other = await asyncio.to_thread(outcome.get, True, 20)
            self.assertEqual(sorted([response.status, other]), [200, 409])
        finally:
            gate.set()
            await asyncio.to_thread(proc.join, 10)
            outcome.close()
        self.assertEqual(proc.exitcode, 0)
        with self.db.connection() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM voice_jobs").fetchone()[0], 1)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM approval_outbox").fetchone()[0], 0)
            self.assertEqual(
                db.execute("SELECT COUNT(*) FROM events WHERE action='approve'").fetchone()[0], 1
            )
