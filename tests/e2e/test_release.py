"""Offline topic-to-package rehearsal. Run as a module to use installed VieNeu and Whisper."""

import asyncio
import json
import shutil
import wave
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from agents.growth.publisher import status
from agents.production.editor import binary, render
from core.exceptions import InvalidAction
from core.state import WAITING
from infrastructure.repositories import Store
from integrations.discord.delivery import deliver_one
from integrations.discord.video import review
from integrations.discord.voice_approval import VoiceApprovalView
from tests.support import PipelineFixture
from tools.acceptance_video import audit_cues
from workflows.production_graph import render_voice_job
from workflows.visual_graph import visual_tick


async def synthetic_voice(items, output, checkpoint_dir):
    for item in items:
        with wave.open(str(checkpoint_dir / f"{item['index']:03}.wav"), "wb") as f:
            f.setparams((1, 2, 48000, 0, "NONE", ""))
            f.writeframes((b"\x00\x08" * 48 + b"\x00\xf8" * 48) * 750)


class Release(PipelineFixture):
    local_voice = False

    @patch("agents.growth.publisher.client", side_effect=AssertionError("No publishing client allowed"))
    async def test_topic_to_package(self, client):
        try:
            binary("ffmpeg")
            binary("ffprobe")
        except InvalidAction:
            if self.local_voice:
                raise
            self.skipTest("FFmpeg unavailable")
        root = self.db.path.parent / "projects"
        root.mkdir()
        self.bot.projects = root
        self.db = self.bot.store = Store(self.db.path, "langgraph")
        key = await self.draft(mode="manual")
        self.assertEqual(self.db.get(key)["status"], WAITING)
        self.assertTrue(await self.step())  # persist the LangGraph approval interrupt
        self.assertIsNone(self.db.claim_voice())
        channel = SimpleNamespace(send=AsyncMock(return_value=SimpleNamespace(id=11)))
        self.bot.get_partial_messageable = Mock(return_value=channel)
        await deliver_one(self.db, self.bot.send_approval)
        await channel.send.call_args.kwargs["view"].children[0].callback(self.interaction)
        self.assertEqual(self.db.get(key)["status"], "SCRIPT_APPROVED")
        await self.step()
        # Reopen the queue after approval, without relying on process-local state.
        self.db = self.bot.store = Store(self.db.path, "langgraph")
        self.db.setup()
        await render_voice_job(
            self.db, root, self.db.claim_voice(), None if self.local_voice else synthetic_voice
        )
        self.assertIsNone(self.db.claim_visual())
        self.interaction.message = SimpleNamespace(edit=AsyncMock())
        voice_view = VoiceApprovalView(key, 1)
        await voice_view.children[0].callback(self.interaction)
        self.interaction.message.edit.assert_awaited_once_with(view=voice_view)
        self.assertTrue(all(button.disabled for button in voice_view.children))
        delivered = AsyncMock(return_value=SimpleNamespace(id=12))
        for _ in range(2):
            self.assertTrue(await visual_tick(self.db, root, delivered))
        delivered.assert_awaited_once()
        args = self.db, root, 2, key
        folder = await asyncio.to_thread(render, *args, effects=True, word_sync=self.local_voice)
        youtube = self.bot.tree.get_command("youtube", guild=self.bot.guild).callback
        with self.assertRaises(InvalidAction):
            await youtube(self.interaction, key, "prepare")
        self.assertFalse((folder / "youtube.json").exists())
        with self.assertRaises(InvalidAction):
            review(args, "approve", "wrong-revision", None)
        self.assertEqual(review(args, "approve", folder.name, None)[1], "approved")
        await youtube(self.interaction, key, "prepare")
        meta = json.loads((folder / "youtube.json").read_text("utf8"))
        self.assertEqual(meta["title"], "Cây xanh")
        self.assertGreater((folder / "thumbnail.jpg").stat().st_size, 0)
        self.assertIsNone(status(self.db, key))
        client.assert_not_called()
        quality = json.loads((folder / "quality.json").read_text("utf8"))
        self.assertLessEqual(quality["av_delta_ms"], 150)
        self.assertGreater(quality["motion"]["frames"], 0)
        cues = audit_cues(folder)
        if self.local_voice:
            self.assertIn(quality["word_sync"]["status"], ("ok", "partial", "low_confidence"))
            dest = Path("reports") / ("demo-release-" + folder.name)
            dest.mkdir(parents=True)
            for name in (
                "video.mp4",
                "voice.srt",
                "voice.ass",
                "alignment.json",
                "quality.json",
                "probe.json",
                "thumbnail.jpg",
                "youtube.json",
                "credits.txt",
            ):
                shutil.copy2(folder / name, dest / name)
            summary = dict(
                mocked=["Discord", "HTTP", "Gemini", "billing preflight", "approvals"],
                engine="langgraph",
                voice="VieNeu",
                alignment=quality["word_sync"],
                quality=quality["quality"],
                review="simulated",
                subtitles=cues,
                uploaded=False,
            )
            (dest / "rehearsal.json").write_text(json.dumps(summary, indent=2), "utf8")
            print(dest, flush=True)


if __name__ == "__main__":
    import unittest

    Release.local_voice = True
    unittest.main()
