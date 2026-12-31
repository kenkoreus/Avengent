import json
import secrets
import unittest
from unittest.mock import patch

from agents.production.artifacts import AGENT_ID
from agents.production.catalog import YouTubeOutputs
from core.config import channel_scope
from infrastructure.api_access import Access
from infrastructure.artifact_catalog import Catalog
from infrastructure.repositories import Store
from integrations.api.server import create_app
from tests.integration import test_operations_api as base
from workflows.catalog import sync_one


class SyncTests(unittest.IsolatedAsyncioTestCase):
    request = base.ApiTests.request

    def setUp(self):
        base.ApiTests.setUp(self)
        self.other = Store(self.db.path, scope="another")
        self.grants = Access(self.db.path, scope="another")
        self.catalog = "/v1/agents/" + AGENT_ID + "/artifacts"

    def test_restart_concurrent_revision(self):
        original = YouTubeOutputs.scan

        def revise(outputs, key):
            result = original(outputs, key)
            self.db.decide(key, 1, 123, "revise")
            self.db.submit(key, 123, "second", 321)
            return result

        with patch.object(YouTubeOutputs, "scan", revise):
            self.assertTrue(sync_one(self.db, self.projects))
        restarted = Store(self.db.path)
        restarted.setup()
        self.assertTrue(sync_one(restarted, self.projects))
        self.assertFalse(sync_one(restarted, self.projects))
        items = Catalog(restarted).page(AGENT_ID, True)["items"]
        self.assertEqual([i["version"] for i in items], ["2", "1"])
        self.assertEqual(Catalog(restarted).page(AGENT_ID, False)["items"], [])

    def test_retry_and_new_signal(self):
        with patch.object(YouTubeOutputs, "scan", side_effect=OSError):
            with self.assertLogs(level="ERROR"):
                self.assertTrue(sync_one(self.db, self.projects))
        self.assertFalse(sync_one(self.db, self.projects))
        self.db.queue_catalog(self.key)
        self.assertTrue(sync_one(self.db, self.projects))
        self.assertEqual(len(Catalog(self.db).page(AGENT_ID, True)["items"]), 1)

    def test_production_signals(self):
        sync_one(self.db, self.projects)
        self.db.decide(self.key, 1, 123, "approve", voice=True)
        for sql in (
            "UPDATE voice_jobs SET state='WAITING_VOICE_APPROVAL'",
            "UPDATE visual_jobs SET state='VISUAL_READY'",
            "UPDATE assisted_runs SET stage='PACKAGE'",
            "UPDATE assisted_runs SET stage='REVIEW'",
        ):
            with self.db.connection(True) as db:
                db.execute(
                    "INSERT OR IGNORE INTO visual_jobs(task_id,version,state) VALUES(?,1,'NEW')", (self.key,)
                )
                db.execute("INSERT OR IGNORE INTO assisted_runs(task_id,channel) VALUES(?,1)", (self.key,))
                db.execute(sql)
            self.assertTrue(sync_one(self.db, self.projects))
            self.assertFalse(sync_one(self.db, self.projects))

    async def test_channel_isolation(self):
        token = secrets.token_urlsafe(32)
        self.grants.grant(token, AGENT_ID, "admin", 1)
        key = self.other.create(123, "Private topic", "")
        self.other.submit(key, 123, "secret", 321)
        self.assertTrue(sync_one(self.db, self.projects))
        self.assertTrue(sync_one(self.db, self.projects))
        foreign = Catalog(self.other).page(AGENT_ID, True)["items"][0]["entry_id"]
        Catalog(self.other).visibility(AGENT_ID, foreign, 123, True)
        self.assertEqual((await self.request(token)).status, 401)
        private = self.path.replace(self.key, key)
        self.assertEqual((await self.request(self.admin, private)).status, 404)
        self.assertEqual((await self.request(self.admin, private, self.vote)).status, 404)
        self.assertEqual(
            (await self.request(self.admin, self.catalog + "/refresh/" + key, post=True)).status, 404
        )
        path = self.catalog + "/" + foreign
        self.assertEqual((await self.request(self.admin, path + "/revoke", post=True)).status, 404)
        self.assertEqual((await self.request(self.viewer, path + "/download")).status, 404)
        self.assertEqual(json.loads((await self.request(self.viewer, self.catalog)).text)["items"], [])
        self.assertNotIn(key, (await self.request(self.admin, self.path.rsplit("/", 1)[0])).text)
        self.app = create_app(self.other, self.grants, projects=self.projects)
        self.app.freeze()
        self.assertEqual((await self.request(token, private)).status, 200)
        self.assertEqual((await self.request(token, path + "/download")).body, b"secret")
        self.assertEqual((await self.request(self.admin, private)).status, 401)

    def test_production_binding(self):
        with self.assertRaises(ValueError):
            self.other.bind_production()
        self.db.bind_production()
        self.db.bind_production()
        with self.assertRaises(ValueError):
            self.other.create(123, "Foreign", "")
        self.assertEqual(self.other.scoped_recent(), [])
        fresh = Store(self.db.path.with_name("fresh.sqlite3"), scope="another")
        fresh.setup()
        fresh.bind_production()
        self.assertTrue(fresh.in_scope(fresh.create(1, "Scoped", "")))
        with self.assertRaises(ValueError):
            Store(fresh.path).bind_production()

    def test_scope_grants_and_legacy(self):
        self.assertEqual(channel_scope({}), "legacy")
        with self.assertRaises(ValueError):
            channel_scope({"AVENGENT_CHANNEL": "bad:name"})
        with self.assertRaises(ValueError):
            create_app(self.db, self.grants)
        actor = self.grants.grant(self.admin, AGENT_ID, "viewer", 1)
        self.assertEqual(self.grants.authenticate(self.admin)[1][AGENT_ID], "viewer")
        self.grants.revoke(actor, AGENT_ID)
        self.assertIsNone(self.grants.authenticate(self.admin))
        self.assertEqual(self.access.authenticate(self.admin)[1][AGENT_ID], "admin")
        with self.db.connection(True) as db:
            db.execute("DELETE FROM task_channels")
        self.assertTrue(self.db.in_scope(self.key))
        self.assertFalse(self.other.in_scope(self.key))
