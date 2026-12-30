import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from agents.production.perception import reconsider
from core.exceptions import InvalidAction
from services.media import library, vision
from services.research.http import fetch
from tools.footage import nasa_url, search


class Footage(unittest.IsolatedAsyncioTestCase):
    async def test_source(self):
        url = "https://images-assets.nasa.gov/video/ID/ID~orig.mp4"
        self.assertTrue(nasa_url(url))
        for bad in (url + "?x", url.replace("/ID/", "/other/"), url.replace("gov", "gov.local")):
            self.assertFalse(nasa_url(bad))
        with self.assertRaises(ValueError):
            await fetch("https://example.org/file.mp4", nasa_video=True)
        with (
            patch(
                "tools.footage.fetch",
                new_callable=AsyncMock,
                return_value=(
                    "",
                    "application/json",
                    json.dumps({"collection": {"items": [{"data": [{"title": "Sea", "nasa_id": "ID"}]}]}}),
                ),
            ) as get,
            patch("builtins.print") as output,
        ):
            await search("sea")
            self.assertEqual(json.loads(output.call_args.args[0])["candidate"], url)
            self.assertEqual(get.call_args.kwargs["redirects"], 0)

    def test_explicit_pack_access(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pack = root / "_footage" / "coast"
            pack.mkdir(parents=True)
            (pack / "wave.webm").write_bytes(b"dummy")
            row = dict(
                title="Ocean waves",
                creator="Owner",
                source="camera",
                license="owned",
                approved=False,
                file="wave.webm",
            )
            manifest = pack / "library.json"
            manifest.write_text(json.dumps([row]))
            folder = root / "project/visuals/v1/voice-1"
            assets = folder.parents[1] / "assets"
            assets.mkdir(parents=True)
            links = assets / "packs.json"
            links.write_text('["coast"]')
            self.assertFalse(library.catalog(folder))
            manifest.write_text(json.dumps([row | dict(approved=True)]))
            self.assertEqual(len(library.catalog(folder)), 1)
            links.write_text("[]")
            self.assertFalse(library.catalog(folder))
            links.write_text('["../coast"]')
            with self.assertRaises(InvalidAction):
                library.catalog(folder)

    def test_context_cannot_hide_conflict(self):
        slots = [
            dict(
                key=str(n),
                scene=1,
                number=n,
                narration=f"text {n}",
                shot=dict(start=n, asset=dict(query=f"shot {n}")),
            )
            for n in (1, 2)
        ]
        flag = dict(slot="2", code="mismatch", at=5)

        def check():
            return reconsider(flag, slots[1], slots, [b""] * 3, 0.18)

        with patch.object(vision, "scores") as scores:
            scores.return_value = [[0.25] * 3, [0.24] * 3, [0.26] * 3, [0.25] * 3]
            self.assertTrue(check())
            scores.return_value[3][1] = 0.32
            self.assertIsNone(check())
            scores.side_effect = OSError()
            self.assertIsNone(check())
            flag["confident"] = True
            scores.reset_mock()
            self.assertIsNone(check())
            scores.assert_not_called()
