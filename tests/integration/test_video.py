import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

from agents.production.editor import binary, render
from agents.production.recording import voice
from agents.production.storyboard import storyboard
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
        with patch("agents.production.recording.generate_audio", side_effect=fake_audio):
            self.audio, _ = voice(*self.args, "generate")
        voice(*self.args, "approve", revision=self.audio.name)

    @patch("agents.production.commons.download")
    @patch("agents.production.commons.search")
    async def test_auto_deduplicates_and_preserves(self, search, download):
        search.return_value = [{"page_id": 1, "title": "Demo A"}, {"page_id": 2, "title": "Demo B"}]
        download.side_effect = lambda item: (dict(item, file=str(item["page_id"]) + ".jpg"), b"sample")
        cmd = self.bot.tree.get_command("visual", guild=self.bot.guild).callback
        i = Mock(client=self.bot, guild_id=5, response=AsyncMock(), edit_original_response=AsyncMock())
        i.user.id = 1
        for _ in range(2):
            await cmd(i, self.args[-1], "auto")
        self.assertEqual(download.await_count, 2)
        self.assertEqual([s["asset"]["page_id"] for s in storyboard(*self.args)[1]["scenes"]], [1, 2])

    @patch("agents.production.commons.download")
    @patch("agents.production.commons.search")
    async def test_auto_video_is_scoped_and_falls_back(self, search, download):
        search.side_effect = [
            TimeoutError(),
            [dict(page_id=7, title="Desert")],
            [dict(page_id=42, title="River")],
        ]
        download.return_value = (dict(page_id=42, kind="video", file="river.webm"), b"sample")
        cmd = self.bot.tree.get_command("visual", guild=self.bot.guild).callback
        i = Mock(client=self.bot, guild_id=5, response=AsyncMock(), edit_original_response=AsyncMock())
        i.user.id = 1
        await cmd(i, self.args[-1], "auto-video", scene=2, query="river")
        self.assertFalse(any(row["asset"] for row in storyboard(*self.args)[1]["scenes"]))
        await cmd(i, self.args[-1], "auto-video", scene=2, query="river")
        download.assert_not_awaited()
        self.assertIn("1 cảnh thiếu", i.edit_original_response.call_args.kwargs["content"])
        await cmd(i, self.args[-1], "auto-video", scene=2, query="river")
        rows = storyboard(*self.args)[1]["scenes"]
        self.assertIsNone(rows[0]["asset"])
        self.assertEqual(rows[1]["asset"]["page_id"], 42)
        search.assert_awaited_with("river", video=True)
        download.assert_awaited_once()

    def test_silent_webm_overlay(self):
        import hashlib
        import subprocess

        try:
            ff = binary("ffmpeg")
            binary("ffprobe")
        except InvalidAction:
            self.skipTest("FFmpeg unavailable")
        source, _ = storyboard(*self.args)
        raw = subprocess.run(
            [
                ff,
                "-v",
                "error",
                "-f",
                "lavfi",
                "-i",
                "color=green:s=320x180:d=0.4",
                "-an",
                "-c:v",
                "libvpx",
                "-f",
                "webm",
                "pipe:1",
            ],
            capture_output=True,
            check=True,
        ).stdout
        name = hashlib.sha256(raw).hexdigest() + ".webm"
        (source / name).write_bytes(raw)
        (source / "scene-2.json").write_text(
            json.dumps(dict(kind="video", file=name, title="Example", license="CC0"))
        )
        result = render(*self.args)
        self.assertIn("audio removed", (result / "credits.txt").read_text("utf8"))
        self.assertTrue((result / "quality.json").is_file())
        (source / name).write_bytes(b"tampered")
        with self.assertRaises(InvalidAction):
            render(*self.args)

    def test_render_and_review(self):
        try:
            binary("ffmpeg")
            binary("ffprobe")
        except InvalidAction:
            self.skipTest("FFmpeg unavailable")
        folder = render(*self.args, music=self.audio / "voice.wav", effects=True)
        report = json.loads((folder / "quality.json").read_text("utf8"))
        self.assertEqual(report["visual_mode"], "textless")
        self.assertTrue(report["burn_captions"])
        self.assertGreater(report["effects"]["count"], 0)
        self.assertGreater(report["motion"]["frames"], 1)
        self.assertFalse((folder / "effects.wav").exists())
        self.assertIn("00:00:01,000", (folder / "voice.srt").read_text(encoding="utf-8"))
        self.assertEqual(review(self.args, "preview", None, None)[1], "pending")
        with self.assertRaises(InvalidAction):
            review(self.args, "approve", "old", None)
        self.assertEqual(review(self.args, "approve", folder.name, None)[1], "approved")
        with self.assertRaises(InvalidAction):
            review(self.args, "revise", folder.name, "edit")


class QueuedVideo(unittest.IsolatedAsyncioTestCase):
    async def test_render_with_hook(self):
        import wave

        from tools.demo_video import demo

        try:
            binary("ffmpeg")
            binary("ffprobe")
        except InvalidAction:
            self.skipTest("FFmpeg unavailable")

        async def synth(items, output, checkpoint_dir):
            for item in items:
                with wave.open(str(checkpoint_dir / f"{item['index']:03}.wav"), "wb") as f:
                    f.setparams((1, 2, 48000, 0, "NONE", ""))
                    f.writeframes(bytes([1, 10]) * 24000)

        with tempfile.TemporaryDirectory() as temp:
            folder = await demo(Path(temp), synth)
            board = json.loads((folder / "storyboard.json").read_text("utf8"))
            self.assertEqual([r["local"]["index"] for r in board["scenes"]], [0, 1])
            self.assertIn("chuyến đi", (folder / "voice.srt").read_text("utf8"))
            self.assertTrue((folder / "thumbnail.jpg").is_file())
            self.assertTrue((folder / "video.mp4").is_file())
