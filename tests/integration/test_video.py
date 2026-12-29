import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

from agents.production.editor import binary, render
from agents.production.storyboard import storyboard
from agents.production.voice import voice
from core.exceptions import InvalidAction
from integrations.discord.client import AgentBot
from integrations.discord.video import review
from tests.integration.test_voice import fake_audio


class Video(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.bot = AgentBot(5, 1, self.root / "test.db", projects=self.root)
        db = self.bot.store
        db.setup()
        key = db.create(1, "Demo", "")
        db.submit(key, 1, json.dumps({"scenes": [{"narration": "Bầu trời xanh."}] * 2}), 2)
        db.decide(key, 1, 1, "approve")
        self.args = db, self.root, 1, key
        with patch("agents.production.voice.generate_audio", side_effect=fake_audio):
            self.audio, _ = voice(*self.args, "generate")
        voice(*self.args, "approve", revision=self.audio.name)

    @patch("agents.production.visual.download")
    @patch("agents.production.visual.search")
    async def test_auto_deduplicates_and_preserves(self, search, download):
        search.return_value = [{"page_id": 1}, {"page_id": 2}]
        download.side_effect = lambda item: (dict(item, file=str(item["page_id"]) + ".jpg"), b"sample")
        cmd = self.bot.tree.get_command("visual", guild=self.bot.guild).callback
        i = Mock(client=self.bot, guild_id=5, response=AsyncMock(), edit_original_response=AsyncMock())
        i.user.id = 1
        for _ in range(2):
            await cmd(i, self.args[-1], "auto")
        self.assertEqual(download.await_count, 2)
        self.assertEqual([s["asset"]["page_id"] for s in storyboard(*self.args)[1]["scenes"]], [1, 2])

    def test_render_and_review(self):
        try:
            binary("ffmpeg")
            binary("ffprobe")
        except InvalidAction:
            self.skipTest("FFmpeg unavailable")
        folder = render(*self.args, music=self.audio / "voice.wav")
        self.assertIn("00:00:01,000", (folder / "voice.srt").read_text(encoding="utf-8"))
        self.assertEqual(review(self.args, "preview", None, None)[1], "pending")
        with self.assertRaises(InvalidAction):
            review(self.args, "approve", "old", None)
        self.assertEqual(review(self.args, "approve", folder.name, None)[1], "approved")
        with self.assertRaises(InvalidAction):
            review(self.args, "revise", folder.name, "edit")
