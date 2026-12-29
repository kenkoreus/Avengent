import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

from agents.growth.analytics import analytics, fetch
from core.exceptions import InvalidAction
from integrations.discord.client import AgentBot
from services.memory.notes import manage, lookup


class Analytics(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.bot = AgentBot(5, 1, Path(tmp.name) / "test.db")
        self.db = self.bot.store
        self.db.setup()
        self.keys = []
        for title in ["A", "B", "C"]:
            key = self.db.create(1, title, "")
            self.db.submit(key, 1, "script", 2)
            self.db.decide(key, 1, 1, "approve")
            self.keys.append(key)
        self.key = self.keys[0]

    def call(self, action, index=0, **kwargs):
        return analytics(self.db, 5, 1, action, self.keys[index], **kwargs)

    def record(self, index=0, **kwargs):
        return self.call("record", index, views=200, minutes=30+index, retention=40+index, **kwargs)

    def test_comparison(self):
        self.record()
        self.record(1)
        self.record(2, days=7)
        report = self.call("compare")
        self.assertNotIn(self.keys[2], report)
        self.assertLess(report.index(self.keys[1]), report.index(self.key))
        self.assertIn("trung vị", self.call("suggest"))
        with self.assertRaises(InvalidAction):
            analytics(self.db, 9, 1, "report", self.key)

    def test_memory(self):
        self.record()
        draft = self.call("suggest")
        code = draft.split("`")[1]
        self.assertFalse(lookup(self.db, 5, 1))
        manage(self.db, 5, 1, "save", self.key, "Keep this")
        with self.assertRaises(InvalidAction):
            self.call("approve", confirm="wrong")
        self.call("approve", confirm=code)
        note = lookup(self.db, 5, 1)[0]["note"]
        self.assertTrue(note.startswith("Keep this"))
        self.assertIn("Đề xuất", note)
        with self.assertRaises(InvalidAction):
            self.call("approve", confirm=code)

    def test_stale_and_invalid(self):
        self.record()
        code = self.call("suggest").split("`")[1]
        self.record(ctr=2)
        with self.assertRaises(InvalidAction):
            self.call("approve", confirm=code)
        for args in (dict(days=0), dict(ctr=101), dict(until="invalid")):
            with self.assertRaises(InvalidAction):
                self.record(**args)

    @patch("agents.growth.analytics.fetch")
    def test_sync(self, read):
        with self.db.connection(True) as db:
            db.execute("INSERT INTO youtube_posts VALUES(?,?,?,'public',NULL,'now')", (self.key,"v1","vid"))
        self.record(ctr=4.6)
        read.return_value = 300, 800, 55
        self.assertIn("4.60%", self.call("sync"))
        read.side_effect = InvalidAction("empty")
        with self.assertRaises(InvalidAction):
            self.call("sync")
        self.assertIn("300", self.call("report"))

    @patch("googleapiclient.discovery.build")
    @patch("google.oauth2.credentials.Credentials.from_authorized_user_file")
    @patch("agents.growth.analytics.READ_TOKEN")
    def test_api(self, token, creds, build):
        query = build.return_value.reports.return_value.query
        query.return_value.execute.return_value = {
            "columnHeaders": [{"name": x} for x in ["estimatedMinutesWatched", "views", "averageViewPercentage"]],
            "rows": [[100, 30, 55.6]]}
        self.assertEqual(fetch("vid", "2025-01-01", "2025-01-10"), (30, 100, 55.6))
        self.assertEqual(query.call_args.kwargs["filters"], "video==vid")

    async def test_admin(self):
        cmd = self.bot.tree.get_command("analytics", guild=self.bot.guild).callback
        i = Mock(client=self.bot, guild_id=5, response=AsyncMock(), edit_original_response=AsyncMock())
        i.user.id = 2
        await cmd(i, "record", self.key, views=5, minutes=3, retention=40)
        i.edit_original_response.assert_not_called()
        i.user.id = 1
        await cmd(i, "record", self.key, views=5, minutes=3, retention=40)
        i.response.defer.assert_awaited_once_with(ephemeral=True)
        self.assertIn("5 lượt xem", i.edit_original_response.call_args.kwargs["content"])
