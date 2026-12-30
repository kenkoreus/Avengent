import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

from PIL import Image

from agents.production.visual import build, source_for
from core.exceptions import InvalidAction
from infrastructure.repositories import Store
from workflows.visual_graph import visual_tick


class VisualTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.store = Store(self.root / "db.sqlite3")
        self.store.setup()
        self.key = self.store.create(1, "title", "")
        self.store.submit(self.key, 1, "script", 3)
        self.store.decide(self.key, 1, 1, "approve", voice=True)
        job = self.store.claim_voice()
        self.store.update_voice(job, state="WAITING_VOICE_APPROVAL", release=True, total=1)
        self.timeline = dict(
            task=self.key,
            version=1,
            script_version=1,
            seconds=5,
            scenes=[dict(index=0, start=0, end=5, text="Trợ lý AI làm được gì?", visual="Demo")],
        )
        audio = self.root / self.key / "audio" / "v1"
        audio.mkdir(parents=True)
        (audio / "timeline.json").write_text(json.dumps(self.timeline))

    async def test_gate_retry_and_cache(self):
        with self.assertRaises(InvalidAction):
            self.store.start_visual(self.key)
        self.assertIsNone(self.store.claim_visual())
        self.store.decide_voice(self.key, 1, 1, "approve")
        send = AsyncMock(side_effect=[OSError(), SimpleNamespace(id=2)])
        await visual_tick(self.store, self.root, send)
        row = self.store.visual_status(self.key)
        self.assertEqual(row["state"], "VISUAL_SENDING")
        folder = self.root / self.key / "visuals" / row["revision"]
        frame = json.loads((folder / "storyboard.json").read_text())["frames"][0]
        with Image.open(folder / frame["file"]) as im:
            self.assertEqual(im.size, (1920, 1080))
        with Image.open(folder / "motion.webp") as im:
            self.assertTrue(im.is_animated)
        await visual_tick(self.store, self.root, send)
        with self.store.connection(True) as db:
            db.execute("UPDATE visual_jobs SET due=0")
        await visual_tick(Store(self.store.path), self.root, send)
        self.assertEqual(self.store.visual_status(self.key)["state"], "VISUAL_READY")
        self.assertFalse(await visual_tick(self.store, self.root, send))
        self.assertEqual(build(self.root, dict(task_id=self.key, version=1, script_version=1)), folder)

    async def test_video_uses_approved_timeline_and_rejects_stale_assets(self):
        from agents.production.recording import voice
        from agents.production.storyboard import storyboard

        args = self.store, self.root, 1, self.key
        with self.assertRaises(InvalidAction):
            storyboard(*args)
        with self.assertRaises(InvalidAction):
            voice(*args, "generate")
        self.store.decide_voice(self.key, 1, 1, "approve")
        with self.assertRaises(InvalidAction):
            storyboard(*args)
        for _ in range(2):
            await visual_tick(self.store, self.root, AsyncMock(return_value=SimpleNamespace(id=2)))
        folder, board = storyboard(*args)
        self.assertEqual(board["scenes"][0]["text"], self.timeline["scenes"][0]["text"])
        self.assertEqual(board["scenes"][0]["local"]["index"], 0)
        self.assertEqual(folder.name, "voice-1")
        self.timeline["version"] = 2
        (self.root / self.key / "audio/v1/timeline.json").write_text(json.dumps(self.timeline))
        with self.assertRaises(InvalidAction):
            storyboard(*args)

    def test_worker_process_exit_preserves_director_checkpoint(self):
        import subprocess
        import sys
        from unittest.mock import patch

        from agents.production.visual import plan_job

        self.store.decide_voice(self.key, 1, 1, "approve")
        child = """
import os,sys
from pathlib import Path
from agents.production.visual import plan_job
from infrastructure.repositories import Store
root=Path(sys.argv[1])
store=Store(root/'db.sqlite3')
job=store.claim_visual()
plan_job(root,job)
os._exit(23)
"""
        result = subprocess.run([sys.executable, "-c", child, str(self.root)], timeout=30)
        self.assertEqual(result.returncode, 23)
        recovered = Store(self.store.path)
        self.assertIsNone(recovered.claim_visual())
        with recovered.connection(True) as db:
            db.execute("UPDATE visual_jobs SET due=0")
        current = recovered.claim_visual()
        with patch("agents.production.director.direct", side_effect=AssertionError("replanned")):
            plan = plan_job(self.root, current)
        self.assertEqual(plan["scenes"][0]["shots"][0]["end"], 5)
        self.assertIsNone(recovered.claim_visual())

    async def test_direct_selects_only_specified_shots_and_preserves_them(self):
        from unittest.mock import Mock, patch

        from agents.production.storyboard import media_slots, storyboard
        from integrations.discord.client import AgentBot

        self.timeline["seconds"] = 12
        self.timeline["scenes"][0].update(
            end=12,
            text="Một dòng sông. Một chiếc thuyền. Kết thúc.",
            visual="[focus] sông :: Mặt sông [photo: river bank] | [detail] thuyền :: Canoe [video: canoe paddling] | [focus] kết :: Nhãn [graphic]",
        )
        audio = self.root / self.key / "audio/v1"
        (audio / "timeline.json").write_text(json.dumps(self.timeline), encoding="utf8")
        self.store.decide_voice(self.key, 1, 1, "approve")
        for _ in range(2):
            await visual_tick(self.store, self.root, AsyncMock(return_value=SimpleNamespace(id=5)))
        bot = AgentBot(5, 1, self.store.path, projects=self.root)
        interaction = Mock(client=bot, guild_id=5, response=AsyncMock(), edit_original_response=AsyncMock())
        interaction.user.id = 1
        command = bot.tree.get_command("visual", guild=bot.guild).callback
        choices = [
            [dict(page_id=1, title="River bank", kind="image")],
            [dict(page_id=2, title="Canoe", description="paddling", kind="video")],
        ]
        with (
            patch("agents.production.commons.search", side_effect=choices) as search,
            patch(
                "agents.production.commons.download",
                side_effect=lambda item: (dict(item, file=str(item["page_id"])), b"test"),
            ),
        ):
            await command(interaction, self.key, "direct", scene=1, shot=1)
            await command(interaction, self.key, "direct")
            await command(interaction, self.key, "direct")
            self.assertEqual(search.await_count, 2)
            search.assert_awaited_with("canoe paddling", video=True)
        _, board = storyboard(self.store, self.root, 1, self.key)
        slots = list(media_slots(board))
        self.assertEqual([(s["asset"] or {}).get("page_id") for s in slots], [1, 2, None])
        self.assertEqual(slots[1]["shot"]["start"], 4)
        self.assertEqual(slots[1]["shot"]["end"], 8)
        with self.assertRaises(InvalidAction):
            await command(interaction, self.key, "direct", scene=1, shot=4)

    async def test_direct_uses_photo_when_video_missing(self):
        from unittest.mock import Mock, patch

        from agents.production.storyboard import storyboard
        from integrations.discord.client import AgentBot

        self.timeline["scenes"][0]["visual"] = "[focus] River [video: canoe paddling]"
        path = self.root / self.key / "audio/v1/timeline.json"
        path.write_text(json.dumps(self.timeline), encoding="utf8")
        self.store.decide_voice(self.key, 1, 1, "approve")
        for _ in range(2):
            await visual_tick(self.store, self.root, AsyncMock(return_value=SimpleNamespace(id=5)))
        bot = AgentBot(5, 1, self.store.path, projects=self.root)
        interaction = Mock(client=bot, guild_id=5, response=AsyncMock(), edit_original_response=AsyncMock())
        interaction.user.id = 1
        item = dict(page_id=7, title="Canoe paddling", kind="image")
        with (
            patch("agents.production.commons.search", side_effect=[[], [item]]) as search,
            patch(
                "agents.production.commons.download", return_value=(dict(item, file="example.jpg"), b"test")
            ),
        ):
            await bot.tree.get_command("visual", guild=bot.guild).callback(interaction, self.key, "direct")
        self.assertEqual(search.await_count, 2)
        self.assertEqual([c.args for c in search.await_args_list], [("canoe paddling",), ("canoe paddling",)])
        self.assertEqual(
            storyboard(self.store, self.root, 1, self.key)[1]["scenes"][0]["asset"]["kind"], "image"
        )

    async def test_direct_replaces_soft_source_without_clip(self):
        from unittest.mock import Mock, patch

        from agents.production.storyboard import storyboard
        from integrations.discord.client import AgentBot

        self.timeline["scenes"][0]["visual"] = "[detail] Fruit [photo: apple tree]"
        (self.root / self.key / "audio/v1/timeline.json").write_text(
            json.dumps(self.timeline), encoding="utf8"
        )
        self.store.decide_voice(self.key, 1, 1, "approve")
        for _ in range(2):
            await visual_tick(self.store, self.root, AsyncMock(return_value=SimpleNamespace(id=5)))
        bot = AgentBot(5, 1, self.store.path, projects=self.root)
        interaction = Mock(client=bot, guild_id=5, response=AsyncMock(), edit_original_response=AsyncMock())
        interaction.user.id = 1
        items = [dict(page_id=i, title="Apple tree", kind="image", file=f"fruit{i}.jpg") for i in range(5)]
        with (
            patch("agents.production.commons.search", return_value=items),
            patch("agents.production.commons.download", side_effect=lambda i: (i, b"data")) as download,
            patch("services.media.vision.available", return_value=False),
            patch(
                "services.media.vision.inspect_source",
                side_effect=[dict(state="soft", edge_score=0.2), dict(state="ok", edge_score=3.1)],
            ),
        ):
            await bot.tree.get_command("visual", guild=bot.guild).callback(interaction, self.key, "direct")
        folder, board = storyboard(self.store, self.root, 1, self.key)
        self.assertEqual(download.await_count, 2)
        choice = board["scenes"][0]["asset"]
        self.assertEqual(choice["page_id"], 1)
        self.assertEqual(choice["detail"]["edge_score"], 3.1)
        self.assertFalse((folder / "fruit0.jpg").exists())

    async def test_visual_direct_uses_scored_choice(self):
        from unittest.mock import Mock, patch

        from agents.production.storyboard import storyboard
        from integrations.discord.client import AgentBot

        self.timeline["scenes"][0]["visual"] = "[detail] Fruit [photo: apple tree]"
        (self.root / self.key / "audio/v1/timeline.json").write_text(
            json.dumps(self.timeline), encoding="utf8"
        )
        self.store.decide_voice(self.key, 1, 1, "approve")
        for _ in range(2):
            await visual_tick(self.store, self.root, AsyncMock(return_value=SimpleNamespace(id=5)))
        bot = AgentBot(5, 1, self.store.path, projects=self.root)
        interaction = Mock(client=bot, guild_id=5, response=AsyncMock(), edit_original_response=AsyncMock())
        interaction.user.id = 1
        items = [dict(page_id=i, title="Apple tree", kind="image", file=f"fruit{i}.jpg") for i in range(5)]
        with (
            patch("agents.production.commons.search", return_value=items),
            patch("agents.production.commons.download", side_effect=lambda i: (i, b"data")) as download,
            patch("services.media.vision.available", return_value=True),
            patch("services.media.vision.choose", side_effect=lambda pool, term, d: (pool[1], "scored")),
        ):
            await bot.tree.get_command("visual", guild=bot.guild).callback(interaction, self.key, "direct")
        folder, board = storyboard(self.store, self.root, 1, self.key)
        self.assertEqual(download.await_count, 3)
        self.assertEqual(board["scenes"][0]["asset"]["page_id"], 1)
        self.assertFalse((folder / "fruit0.jpg").exists())
        self.assertIn("CLIP", interaction.edit_original_response.call_args.kwargs["content"])

    def test_local_assets(self):
        Image.new("RGB", (20, 20)).save(self.root / "a.png")
        item = dict(file="a.png", license="owned", creator="test", source="local")
        self.assertEqual(source_for(self.root, item)[1]["creator"], "test")
        for changes in [dict(file="../a.png"), dict(license="unknown"), dict(source="")]:
            with self.assertRaises(ValueError):
                source_for(self.root, item | changes)
