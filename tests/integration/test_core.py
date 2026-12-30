import asyncio
import sqlite3
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from core.config import config
from core.exceptions import InvalidAction
from core.state import WAITING
from infrastructure.repositories import Store
from integrations.discord.approvals import ApprovalView
from integrations.discord.client import AgentBot
from integrations.discord.delivery import deliver_one


class Core(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "test.db"
        self.db = Store(self.path)
        self.db.setup()
        self.key = self.db.create(1, "topic", "")

    def submit(self, text="first"):
        return self.db.submit(self.key, 1, text, 3)

    def rows(self, query):
        with self.db.connection() as db:
            return list(map(tuple, db.execute(query)))

    def test_revisions(self):
        with self.assertRaises(InvalidAction):
            self.db.decide(self.key, 0, 1, "approve")
        self.submit()
        with self.assertRaises(InvalidAction):
            self.submit()
        self.assertEqual(self.db.decide(self.key, 1, 1, "revise"), "REVISION_REQUESTED")
        self.assertEqual(self.submit("second"), 2)
        with self.assertRaises(InvalidAction):
            self.db.decide(self.key, 1, 1, "approve")
        self.assertEqual(self.db.decide(self.key, 2, 1, "reject"), "REJECTED")
        with self.assertRaises(InvalidAction):
            self.submit()
        self.assertEqual(
            self.rows("SELECT version,script FROM script_versions ORDER BY version"),
            [(1, "first"), (2, "second")],
        )
        self.assertIsNone(self.db.claim())

    async def test_duplicate_decisions(self):
        self.submit()
        results = await asyncio.gather(
            *(
                asyncio.to_thread(self.db.decide, self.key, 1, 1, action)
                for action in ("approve", "reject", "approve")
            ),
            return_exceptions=True,
        )
        self.assertEqual(sum(isinstance(r, InvalidAction) for r in results), 2)
        self.assertIn(self.db.get(self.key)["status"], ("SCRIPT_APPROVED", "REJECTED"))
        self.assertEqual(len(self.rows("SELECT * FROM events")), 3)

    async def test_delivery_failure_restart(self):
        self.submit()
        send = AsyncMock(side_effect=OSError("private"))
        with patch("infrastructure.repositories.time.time", return_value=100), self.assertLogs() as logs:
            await deliver_one(self.db, send)
            self.assertIsNone(self.db.claim())
        self.assertNotIn("private", str(logs.output))
        restarted = Store(self.path)
        self.assertEqual(tuple(restarted.setup()[0]), (self.key, 1))
        send = AsyncMock(return_value=SimpleNamespace(id=42))
        with patch("infrastructure.repositories.time.time", return_value=106):
            await deliver_one(restarted, send)
        send.assert_awaited_once()
        self.assertEqual(self.rows("SELECT message_id,attempts FROM approval_outbox"), [(42, 2)])
        self.assertIsNone(restarted.claim())

    def test_crash_lease(self):
        self.submit()
        with patch("infrastructure.repositories.time.time", return_value=10):
            old = self.db.claim()
            self.assertIsNone(self.db.claim())
        current = Store(self.path).claim()
        self.db.finish(old, 3)
        self.db.finish(current, 4)
        self.assertEqual(self.rows("SELECT message_id FROM approval_outbox"), [(4,)])

    def test_legacy(self):
        with self.db.connection(True) as db:
            db.execute("DROP TABLE script_versions")
            db.execute("DROP TABLE approval_outbox")
            db.execute("UPDATE tasks SET script='old',script_version=3,status=?", (WAITING,))
        self.db.setup()
        self.db.setup()
        self.db.retry(self.key, 1, 55)
        job = self.db.claim()
        self.assertEqual((job["script"], job["version"], job["channel_id"]), ("old", 3, 55))

    def test_rollback(self):
        with self.db.connection(True) as db:
            db.execute("""CREATE TRIGGER fail BEFORE INSERT ON events
                          BEGIN SELECT RAISE(ABORT,'test'); END""")
        with self.assertRaises(sqlite3.DatabaseError):
            self.submit()
        self.assertEqual(self.db.get(self.key)["status"], "NEW")
        self.assertFalse(self.rows("SELECT * FROM script_versions"))
        self.assertFalse(self.rows("SELECT * FROM approval_outbox"))
        with self.db.connection(True) as db:
            db.execute("DROP TRIGGER fail")
        self.submit()
        with self.db.connection(True) as db:
            db.execute("DROP TABLE events")
        with self.assertRaises(sqlite3.DatabaseError):
            self.db.decide(self.key, 1, 1, "approve")
        self.assertEqual(self.db.get(self.key)["status"], WAITING)
        self.assertTrue(self.db.claim())

    async def test_discord_adapter(self):
        self.submit("@everyone " * 180)
        bot = AgentBot(2, 1, self.path)
        self.assertEqual(
            {c.name for c in bot.tree.get_commands(guild=bot.guild)},
            {
                "memory",
                "queue",
                "create-video",
                "submit-script",
                "status",
                "retry-approval",
                "voice",
                "visual",
                "video",
                "youtube",
                "analytics",
            },
        )
        bot.tree.sync = AsyncMock()
        bot.add_view = Mock()
        await bot.setup_hook()
        view = bot.add_view.call_args.args[0]
        self.assertIsInstance(view, ApprovalView)
        self.assertTrue(view.is_persistent())
        channel = SimpleNamespace(send=AsyncMock())
        bot.get_partial_messageable = Mock(return_value=channel)
        await bot.send_approval(self.db.claim())
        self.assertLessEqual(len(channel.send.call_args.args[0]), 2000)
        self.assertFalse(channel.send.call_args.kwargs["allowed_mentions"].everyone)
        interaction = SimpleNamespace(
            client=bot,
            user=SimpleNamespace(id=9),
            guild_id=2,
            response=AsyncMock(),
            followup=AsyncMock(),
            edit_original_response=AsyncMock(),
        )
        await view.children[0].callback(interaction)
        self.assertEqual(self.db.get(self.key)["status"], WAITING)
        interaction.user.id = 1
        await view.children[0].callback(interaction)
        self.assertTrue(all(item.disabled for item in view.children))
        self.assertEqual(self.db.get(self.key)["status"], "SCRIPT_APPROVED")
        await bot.close()
        self.assertTrue(bot.worker.done())

    def test_config(self):
        env = dict(DISCORD_GUILD_ID="2", DISCORD_ADMIN_ID="1", DISCORD_BOT_TOKEN="dummy")
        self.assertEqual(config(env)[1:3], (2, 1))
        for key in env:
            with self.assertRaises(ValueError):
                config({**env, key: ""})
        with self.assertRaises(ValueError):
            config(dict(env, DISCORD_ADMIN_ID="abc"))
