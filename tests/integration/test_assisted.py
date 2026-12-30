import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

from core.exceptions import InvalidAction
from infrastructure.assisted import change, get_run, redo_voice, take
from integrations.discord.client import AgentBot
from integrations.discord.dashboard import Controls, decision, refresh, restore
from integrations.discord.voice_worker import voice_tick
from workflows.assisted import check_hd, tick
from workflows.production_graph import render_voice_job
from workflows.visual_graph import visual_tick


async def audio(items, output, checkpoint_dir):
    for item in items:
        with wave.open(str(checkpoint_dir / f"{item['index']:03}.wav"), "wb") as w:
            w.setparams((1, 2, 48000, 0, "NONE", ""))
            w.writeframes((b"\x00\x08" * 30 + b"\x00\xf8" * 30) * 1600)


class Assisted(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.bot = AgentBot(5, 1, self.root / "db", projects=self.root)
        self.store = self.bot.store
        self.store.setup()
        self.key = self.store.create(1, "Forest", "", channel=3, assisted=True)
        self.store.submit(self.key, 1, "Forest and river", 3)
        self.store.decide(self.key, 1, 1, "approve", voice=True)

    def row(self):
        return get_run(self.store, self.key)

    async def ready(self):
        await render_voice_job(self.store, self.root, self.store.claim_voice(), renderer=audio)
        send = AsyncMock()
        await voice_tick(self.store, self.root, send)
        self.assertEqual(self.row()["voice"], "VOICE_APPROVED")
        for _ in range(2):
            await visual_tick(self.store, self.root, send)
        send.assert_not_awaited()
        self.assertEqual(self.row()["visuals"], "VISUAL_READY")

    async def test_local_workflow(self):
        await self.ready()
        with (
            patch("workflows.assisted.select_assets") as select,
            patch("agents.growth.publisher.client") as api,
        ):
            await tick(self.bot)
            self.assertEqual(self.row()["stage"], "PACKAGE")
            self.store.setup()
            await tick(self.bot)
            row = self.row()
            self.assertEqual(row["stage"], "REVIEW")
            self.assertFalse(await tick(self.bot))
            select.assert_not_called()
            api.assert_not_called()
            self.assertTrue(Controls(row).is_persistent())
            change(self.store, row, message=15, next_edit=0)
            channel = Mock()
            channel.get_partial_message.return_value.edit = AsyncMock()
            with patch.object(self.bot, "get_partial_messageable", return_value=channel):
                await refresh(self.bot, self.row())
                await refresh(self.bot, self.row())
            channel.get_partial_message.return_value.edit.assert_awaited_once()
            with patch.object(self.bot, "add_view") as add:
                await restore(self.bot)
                add.assert_called_once()
            redo_voice(self.store, row, 1, 1)
            self.assertEqual(self.row()["version"], 2)
            with self.assertRaises(InvalidAction):
                redo_voice(self.store, row, 1, 1)

    async def test_pause_lease_and_retry(self):
        change(self.store, self.row(), paused=1)
        self.assertIsNone(self.store.claim_voice())
        change(self.store, self.row(), paused=0)
        await self.ready()
        first = take(self.store)
        self.assertIsNone(take(self.store))
        change(self.store, first, due=0)
        second = take(self.store)
        with self.assertRaises(InvalidAction):
            change(self.store, first, stage="REVIEW")
        change(self.store, second, token=None, due=0)
        with patch("workflows.assisted.execute", side_effect=OSError):
            for _ in range(2):
                await tick(self.bot)
                change(self.store, self.row(), due=0)
        self.assertTrue(self.row()["paused"])
        self.assertIsNone(take(self.store))

    async def test_legacy_and_admin(self):
        self.assertIsNone(get_run(self.store, self.store.create(1, "Manual", "")))
        i = Mock(client=self.bot, guild_id=5, channel_id=3, response=AsyncMock(), followup=AsyncMock())
        i.user.id = 2
        await decision(i, self.key, 0, "pause", {})
        self.assertFalse(self.row()["paused"])
        i.user.id = 1
        await decision(i, self.key, 0, "pause", {})
        with self.assertRaises(InvalidAction):
            await decision(i, self.key, 0, "pause", {})

    async def test_create_command(self):
        i = Mock(
            client=self.bot,
            guild_id=5,
            channel_id=3,
            response=AsyncMock(),
            edit_original_response=AsyncMock(),
        )
        i.user.id = 1
        i.edit_original_response.return_value.id = 1000
        cmd = self.bot.tree.get_command("create-video", guild=self.bot.guild).callback
        await cmd(i, "New")
        new = next(t for t in self.store.recent() if t["topic"] == "New")
        self.assertEqual(get_run(self.store, new["task_id"])["message"], 1000)

    def test_read_only_hd(self):
        row = dict(youtube="private", video_id="abc", attempts=0)
        with patch("agents.growth.publisher.client") as client:
            videos = client.return_value.videos.return_value
            item = dict(
                id="abc",
                status=dict(privacyStatus="private", uploadStatus="processed"),
                contentDetails=dict(definition="sd"),
            )
            videos.list.return_value.execute.return_value = {"items": [item]}
            self.assertEqual(check_hd(row)["stage"], "CHECK_HD")
            item["contentDetails"]["definition"] = "hd"
            self.assertEqual(check_hd(row)["stage"], "PRIVATE")
            videos.insert.assert_not_called()
            videos.update.assert_not_called()

    async def test_private_upload_once_and_channel_check(self):
        from agents.growth.publisher import status
        from integrations.discord.dashboard import publish

        folder = self.root / "r1"
        folder.mkdir()
        (folder / "video.mp4").write_bytes(b"mock")
        (folder / "thumbnail.jpg").write_bytes(b"mock")
        (folder / "youtube.json").write_text("{}")
        change(self.store, self.row(), stage="REVIEW", revision="r1")
        params = {"handle": "@wrong", "audience": "Không"}
        with (
            patch("integrations.discord.dashboard.current", return_value=(folder, "approved")),
            patch("agents.growth.publisher.client") as client,
        ):
            api = client.return_value
            api.channels.return_value.list.return_value.execute.return_value = {
                "items": [{"snippet": {"customUrl": "@demo"}}]
            }
            videos = api.videos.return_value
            videos.insert.return_value.execute.return_value = {
                "id": "abc",
                "status": {"privacyStatus": "private"},
            }
            with self.assertRaises(InvalidAction):
                await publish(self.bot, self.row(), "upload", params)
            videos.insert.assert_not_called()
            row = self.row()
            params["handle"] = "@demo"
            await publish(self.bot, row, "upload", params)
            with self.assertRaises(InvalidAction):
                await publish(self.bot, row, "upload", params)
            videos.insert.assert_called_once()
            self.assertEqual(
                videos.insert.call_args.kwargs["body"]["status"],
                {"privacyStatus": "private", "selfDeclaredMadeForKids": False},
            )
            api.thumbnails.return_value.set.assert_called_once()
            self.assertEqual(status(self.store, self.key)["state"], "private")
            self.assertEqual(self.row()["stage"], "CHECK_HD")
            videos.update.assert_not_called()

    async def test_uncertain_upload_no_replay(self):
        change(self.store, self.row(), stage="UPLOADING")
        with self.store.connection(True) as db:
            db.execute(
                "INSERT INTO youtube_posts(task_id,revision,state,updated_at) VALUES(?, 'rev','upload_pending','now')",
                (self.key,),
            )
        with patch("agents.growth.publisher.client") as api:
            await restore(self.bot)
            self.assertEqual(self.row()["stage"], "VERIFY")
            self.assertFalse(await tick(self.bot))
            api.assert_not_called()

    async def test_public_search_opt_in(self):
        await self.ready()
        with self.store.connection(True) as db:
            db.execute("UPDATE assisted_runs SET public_visuals=1 WHERE task_id=?", (self.key,))
        with patch("workflows.assisted.select_assets") as select:
            await tick(self.bot)
            select.assert_awaited_once()
            self.assertEqual(self.row()["stage"], "RENDER")

    async def test_failed_audio_keeps_manual_gate(self):
        await render_voice_job(self.store, self.root, self.store.claim_voice(), renderer=audio)
        send = AsyncMock()
        send.return_value.id = 88
        with patch("integrations.discord.voice_worker.audio_ok", return_value=False):
            await voice_tick(self.store, self.root, send)
        send.assert_awaited_once()
        self.assertEqual(self.row()["voice"], "WAITING_VOICE_APPROVAL")
        self.assertFalse(await tick(self.bot))
