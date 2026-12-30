import json
import tempfile
import unittest
import wave
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from core.exceptions import InvalidAction
from infrastructure.repositories import Store
from integrations.discord.approvals import ApprovalView
from integrations.discord.client import AgentBot
from integrations.discord.voice_approval import VoiceApprovalView
from integrations.discord.voice_worker import voice_tick
from workflows.production_graph import render_voice_job


class VoiceFlow(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.bot = AgentBot(1, 2, self.root / "demo.db", projects=self.root)
        self.db = self.bot.store
        self.db.setup()
        self.key = self.db.create(2, "title", "")
        self.db.submit(
            self.key,
            2,
            json.dumps(dict(hook="Hello", scenes=[dict(narration="First"), dict(narration="Second")])),
            8,
        )
        self.i = SimpleNamespace(
            client=self.bot,
            user=SimpleNamespace(id=2),
            guild_id=1,
            channel_id=8,
            response=AsyncMock(),
            followup=AsyncMock(),
            message=AsyncMock(),
            edit_original_response=AsyncMock(),
        )
        self.rendered = []

    async def render(self, items, stage, checkpoint_dir):
        for item in items:
            i = item["index"]
            self.rendered.append(i)
            with wave.open(str(checkpoint_dir / f"{i:03}.wav"), "wb") as f:
                f.setparams((1, 2, 48000, 0, "NONE", ""))
                f.writeframes(bytes([1, 10]) * 4800)

    async def test_flow(self):
        await ApprovalView(self.key, 1).children[0].callback(self.i)
        self.assertEqual(self.db.voice_status(self.key)["state"], "VOICE_QUEUED")
        send = AsyncMock(side_effect=[OSError(), SimpleNamespace(id=42)])
        with patch("workflows.production_graph.generate_scenes", self.render):
            await voice_tick(self.db, self.root, send)
            await voice_tick(self.db, self.root, send)
            self.assertEqual(self.db.voice_status(self.key)["attempts"], 1)
            self.db = Store(self.db.path)
            self.db.setup()
            with self.db.connection(True) as db:
                db.execute("UPDATE voice_jobs SET due=0")
            await voice_tick(self.db, self.root, send)
            self.assertFalse(await voice_tick(self.db, self.root, send))
            self.assertEqual(self.rendered, [0, 1, 2])
            first = self.root / self.key / "audio" / "v1"
            timeline = json.loads((first / "timeline.json").read_text())
            self.assertEqual(timeline["seconds"], 0.3)
            self.assertEqual(timeline["scenes"][2]["start"], 0.2)
            view = VoiceApprovalView(*self.db.voice_views()[0])
            self.assertTrue(view.is_persistent())
            await view.decide(self.i, "regenerate", 2)
            with self.assertRaises(InvalidAction):
                self.db.decide_voice(self.key, 1, 2, "approve")
            await voice_tick(self.db, self.root, send)
            self.assertEqual(self.rendered, [0, 1, 2, 2])
            self.assertEqual(
                (first / "hook.wav").read_bytes(), (first.parent / "v2" / "hook.wav").read_bytes()
            )
            await VoiceApprovalView(self.key, 2).children[0].callback(self.i)
            self.assertEqual(self.db.voice_status(self.key)["state"], "VOICE_APPROVED")

    async def test_recovery(self):
        self.db.decide(self.key, 1, 2, "approve", voice=True)
        job = self.db.claim_voice()
        self.assertIsNone(self.db.claim_voice())

        async def fail(items, stage, checkpoint_dir):
            await self.render(items[:1], stage, checkpoint_dir)
            raise RuntimeError()

        with self.assertRaises(RuntimeError):
            await render_voice_job(self.db, self.root, job, fail)
        with self.db.connection(True) as db:
            db.execute("UPDATE voice_jobs SET due=0")
        current = self.db.claim_voice()
        with self.assertRaises(InvalidAction):
            self.db.update_voice(job, done=10)
        await render_voice_job(self.db, self.root, current, self.render)
        self.assertEqual(self.rendered, [0, 1, 2])
        with self.assertRaises(InvalidAction):
            self.db.decide_voice(self.key, 1, 2, "regenerate", 3)
        self.assertEqual(self.db.decide_voice(self.key, 1, 2, "reject"), "VOICE_REJECTED")

    async def test_manual_command(self):
        cmd = self.bot.tree.get_command("voice", guild=self.bot.guild)
        with self.assertRaises(InvalidAction):
            await cmd.callback(self.i, self.key)
        self.db.decide(self.key, 1, 2, "approve")
        self.i.user.id = 9
        await cmd.callback(self.i, self.key)
        self.assertIsNone(self.db.voice_status(self.key))
        self.i.user.id = 2
        await cmd.callback(self.i, self.key)
        await self.bot.tree.get_command("audio-status", guild=self.bot.guild).callback(self.i, self.key)
        self.assertIn("VOICE_QUEUED", self.i.edit_original_response.await_args.kwargs["content"])
