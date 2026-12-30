import json
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

from agents.production.recording import voice
from core.exceptions import InvalidAction
from infrastructure.repositories import Store
from integrations.discord.client import AgentBot
from services.tts.engine import get_audio_duration


def fake_audio(text, path):
    with wave.open(str(path), "wb") as output:
        output.setparams((1, 2, 8000, 0, "NONE", ""))
        output.writeframes((b"\x00\x08" * 10 + b"\x00\xf8" * 10) * 200)


class VoiceTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.store = Store(self.root / "test.sqlite")
        self.store.setup()
        self.key = self.store.create(1, "Demo", "")
        script = json.dumps(
            {
                "scenes": [
                    {"narration": "Xin chào các bạn."},
                    {"narration": "Hôm nay chúng ta cùng tìm hiểu về cây xanh."},
                ]
            }
        )
        self.store.submit(self.key, 1, script, 2)

    def call(self, action, **kwargs):
        return voice(self.store, self.root, 1, self.key, action, **kwargs)

    def test_requires_approval(self):
        with self.assertRaises(InvalidAction):
            self.call("generate")

    def check_roundtrip(self):
        self.store.decide(self.key, 1, 1, "approve")
        first, approved = self.call("generate")
        self.assertFalse(approved)
        timeline = json.loads((first / "timeline.json").read_text())
        self.assertEqual(timeline[0]["end"], timeline[1]["start"])
        self.assertGreater(timeline[0]["end"], 0)
        self.assertEqual(timeline[1]["end"], get_audio_duration(first / "voice.wav"))
        self.assertTrue(self.call("approve", revision=first.name)[1])
        second, approved = self.call("redo", scene=2, revision=first.name)
        self.assertFalse(approved)
        self.assertEqual((first / "1.wav").read_bytes(), (second / "1.wav").read_bytes())
        with self.assertRaises(InvalidAction):
            self.call("approve", revision=first.name)
        with patch("agents.production.recording.generate_audio", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                self.call("redo", scene=1, revision=second.name)
        self.assertEqual(self.call("preview"), (second, False))
        self.assertTrue(self.call("approve", revision=second.name)[1])

    @patch("agents.production.recording.generate_audio", side_effect=fake_audio)
    def test_roundtrip(self, render):
        self.check_roundtrip()
        self.assertEqual(render.call_count, 3)


class VoiceCommand(unittest.IsolatedAsyncioTestCase):
    @patch("agents.production.recording.generate_audio", side_effect=fake_audio)
    async def test_private_preview(self, render):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bot = AgentBot(5, 1, root / "test.db", projects=root)
            bot.store.setup()
            key = bot.store.create(1, "Demo", "")
            bot.store.submit(key, 1, "Xin chào", 2)
            bot.store.decide(key, 1, 1, "approve")
            cmd = bot.tree.get_command("voice", guild=bot.guild)
            i = Mock(client=bot, guild_id=5, response=AsyncMock(), edit_original_response=AsyncMock())
            i.guild.filesize_limit = 100000
            i.user.id = 2
            await cmd.callback(i, key, "generate")
            render.assert_not_called()
            i.user.id = 1
            await cmd.callback(i, key, "generate")
            i.response.defer.assert_awaited_once_with(ephemeral=True)
            files = i.edit_original_response.call_args.kwargs["attachments"]
            self.assertEqual([f.filename for f in files], ["voice.wav", "timeline.json"])
