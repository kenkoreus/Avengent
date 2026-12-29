import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from core.exceptions import InvalidAction
from infrastructure.repositories import Store
from integrations.discord.client import AgentBot
from services.memory.notes import lookup, manage, purge
from services.research.sources import select_sources


class Memory(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = Store(Path(temp.name) / "test.sqlite3")
        self.store.setup()

    def test_approval_and_duplicate(self):
        task = self.store.create(1, "AI Agent là gì?", "")
        self.store.submit(task, 1, "script", 3)
        with self.assertRaises(InvalidAction):
            manage(self.store, 2, 1, "save", task, "note")
        self.store.decide(task, 1, 1, "approve")
        manage(self.store, 2, 1, "save", task, "note")
        self.store.setup()
        self.assertEqual(lookup(self.store, 2, 1, "ai agent LÀ gì", duplicate=True)[0]["version"], 1)
        self.assertFalse(lookup(self.store, 2, 1, "AI", duplicate=True))
        self.assertFalse(lookup(self.store, 3, 1))
        self.assertFalse(lookup(self.store, 2, 9))
        manage(self.store, 2, 1, "delete", task)
        self.assertFalse(lookup(self.store, 2, 1))
        self.assertEqual(self.store.get(task)["script_version"], 1)

    def test_profile(self):
        manage(self.store, 2, 1, "save", "profile", "old")
        manage(self.store, 2, 1, "save", "profile", "new")
        self.assertIn("new", manage(self.store, 2, 1, "view", "PROFILE"))
        self.assertIn("PROFILE", manage(self.store, 2, 1, "search", "NEW"))
        for days in [0, 91]:
            with self.assertRaises(InvalidAction):
                manage(self.store, 2, 1, "save", "style", "new", days)

    def test_expiry(self):
        with patch("services.memory.notes.time.time", return_value=10):
            manage(self.store, 2, 1, "save", "style", "note", 1)
        with patch("services.memory.notes.time.time", return_value=86410):
            self.assertFalse(lookup(self.store, 2, 1))
            purge(self.store)
            with self.store.connection() as db:
                self.assertEqual(db.execute("SELECT count(*) FROM channel_memory").fetchone()[0], 0)

    async def test_private_command(self):
        bot = AgentBot(2, 1, self.store.path)
        command = bot.tree.get_command("memory", guild=bot.guild)
        i = SimpleNamespace(
            client=bot,
            user=SimpleNamespace(id=3),
            guild_id=2,
            response=AsyncMock(),
            edit_original_response=AsyncMock(),
        )
        await command.callback(i, "save", "STYLE", "note")
        self.assertFalse(lookup(self.store, 2, 1))
        i.user.id = 1
        await command.callback(i, "save", "STYLE", "note")
        i.response.defer.assert_awaited_once_with(ephemeral=True)
        self.assertEqual(lookup(self.store, 2, 1)[0]["note"], "note")

    def test_host_priority(self):
        urls = [
            "http://127.0.0.1",
            "https://a.org/1",
            "https://b.org/1",
            "https://b.org/2",
            "https://c.org/1",
        ]
        self.assertEqual(select_sources(urls, ["https://a.org/2"]), [urls[2], urls[4]])
