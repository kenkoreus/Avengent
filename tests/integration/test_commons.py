import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

from agents.production.commons import candidate
from agents.production.recording import voice
from core.exceptions import InvalidAction
from integrations.discord.client import AgentBot
from tests.integration.test_voice import fake_audio


def page(license_name="CC BY 4.0"):
    return {
        "pageid": 42,
        "title": "File:Tree.jpg",
        "imageinfo": [
            {
                "mime": "image/jpeg",
                "thumburl": "https://upload.wikimedia.org/tree.jpg",
                "extmetadata": {
                    "Artist": {"value": "<b>Author</b>"},
                    "LicenseShortName": {"value": license_name},
                    "LicenseUrl": {"value": "https://creativecommons.org/licenses/by/4.0/"},
                },
            }
        ],
    }


class Visual(unittest.IsolatedAsyncioTestCase):
    def test_auto_rank_filters_weak_titles(self):
        from agents.production.commons import rank_choices

        items = [
            {"title": name} for name in ("File:Da_Nang.jpg", "Đà Lạt", "Da Nang beach", "Photo 2026", "")
        ]
        self.assertEqual(rank_choices(items, "Ảnh Đà Nẵng"), [items[0], items[2]])
        self.assertEqual(rank_choices(items, "photo 2026"), [])
        self.assertEqual(rank_choices(items, "video"), [])
        self.assertEqual(rank_choices([{"title": "AI lab"}], "AI"), [{"title": "AI lab"}])

    def test_filter(self):
        self.assertIsNone(candidate(page("CC BY-NC 4.0")))
        bad = page()
        bad["imageinfo"][0]["extmetadata"]["LicenseUrl"]["value"] = "https://example.org"
        self.assertIsNone(candidate(bad))
        self.assertEqual(candidate(page())["author"], "Author")

    @patch("agents.production.recording.generate_audio", side_effect=fake_audio)
    @patch("services.research.http.fetch")
    async def test_flow(self, fetch, render):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bot = AgentBot(5, 1, root / "test.db", projects=root)
            db = bot.store
            db.setup()
            key = db.create(1, "Trees", "")
            db.submit(key, 1, json.dumps({"scenes": [{"visual": "Tree | Leaf", "narration": "Test"}]}), 2)
            db.decide(key, 1, 1, "approve")
            args = (db, root, 1, key)
            audio, _ = voice(*args, "generate")
            cmd = bot.tree.get_command("visual", guild=bot.guild).callback
            i = Mock(client=bot, guild_id=5, response=AsyncMock(), edit_original_response=AsyncMock())
            i.user.id = 1
            with self.assertRaises(InvalidAction):
                await cmd(i, key, "plan")
            voice(*args, "approve", revision=audio.name)
            await cmd(i, key, "plan")
            folder = root / key / "visuals" / "v1" / audio.name

            def first():
                return json.loads((folder / "storyboard.json").read_text(encoding="utf-8"))["scenes"][0]

            self.assertEqual(first()["shots"][1]["start"], 0.25)
            fetch.side_effect = [
                ("", "", json.dumps({"query": {"pages": [page()]}})),
                ("", "image/jpeg", b"\xff\xd8\xfftest"),
            ]
            await cmd(i, key, "search", 1)
            with self.assertRaises(InvalidAction):
                await cmd(i, key, "select", 1, page_id=9)
            await cmd(i, key, "select", 1, page_id=42)
            await cmd(i, key, "preview", 1)
            self.assertEqual(first()["asset"]["license"], "CC BY 4.0")
            self.assertEqual(fetch.await_count, 2)
            voice(*args, "redo", scene=1, revision=audio.name)
            with self.assertRaises(InvalidAction):
                await cmd(i, key, "preview", 1)
