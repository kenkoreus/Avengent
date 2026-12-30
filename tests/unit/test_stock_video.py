import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from services.media import library, stock


def fixture(provider):
    if provider == "pexels":
        return dict(
            videos=[
                dict(
                    url="https://www.pexels.com/video/coast-12/",
                    duration=10,
                    user=dict(name="Alice"),
                    video_files=[
                        dict(
                            width=1920,
                            height=1080,
                            link="https://videos.pexels.com/video-files/12/test.mp4",
                            file_type="video/mp4",
                        )
                    ],
                )
            ]
        )
    return dict(
        hits=[
            dict(
                pageURL="https://pixabay.com/videos/coast-12/",
                duration=10,
                user="Bob",
                tags="ocean, waves",
                videos=dict(large=dict(width=1920, height=1080, url="https://cdn.pixabay.com/video/12.mp4")),
            )
        ]
    )


class Stock(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.assets = self.root / "visuals/assets"
        for context in (
            patch.object(stock, "CACHE", self.root / "cache"),
            patch.dict(os.environ, dict(PEXELS_API_KEY="fixture-one", PIXABAY_API_KEY="fixture-two")),
        ):
            context.start()
            self.addCleanup(context.stop)

    def test_domains(self):
        for value in [
            "https://localhost/12.mp4",
            "https://cdn.pixabay.com.evil.org/12.mp4",
            "https://cdn.pixabay.com/v.mp4?token=x",
            "http://cdn.pixabay.com/12.mp4",
            "https://cdn.pixabay.com@evil.org/12.mp4",
        ]:
            try:
                allowed = stock.valid_clip("pixabay", value)
            except ValueError:
                allowed = False
            self.assertFalse(allowed)
        self.assertFalse(stock.valid_clip("pexels", "https://cdn.pixabay.com/video/a.mp4"))

    async def test_pending_approval_cache(self):
        for provider in stock.API:
            request = AsyncMock(side_effect=[fixture(provider), b"0000ftypdata", b"0000ftypdata"])
            with (
                patch.object(stock, "request", request),
                patch.object(stock, "encode", return_value=(b"clip", dict(state="ok", motion=True))),
            ):
                self.assertEqual(await stock.discover(self.assets, provider, "Ocean coast"), "pending")
                self.assertEqual(await stock.discover(self.assets, provider, "ocean  coast"), "existing")
                self.assertEqual(
                    await stock.discover(self.root / "other" / "assets", provider, "ocean coast"), "pending"
                )
                self.assertEqual(request.await_count, 3)
                self.assertNotIn("key", request.await_args_list[1].kwargs)
                manifest = self.assets / "stock" / stock.digest(provider, "Ocean coast") / "library.json"
                data = json.loads(manifest.read_text())
                self.assertFalse(data[0]["approved"])
                self.assertNotIn("fixture-", manifest.read_text())
                self.assertNotIn("fixture-", next(stock.CACHE.glob("*.json")).read_text())
                folder = self.root / "visuals/v1/voice-1"
                self.assertFalse(any(item["license"] == provider for item in library.catalog(folder)))
                data[0]["approved"] = True
                manifest.write_text(json.dumps(data))
                self.assertTrue(any(item["license"] == provider for item in library.catalog(folder)))

    async def test_missing_key_and_error(self):
        with patch.object(stock, "request", AsyncMock(side_effect=ValueError("failure"))) as call:
            with patch.dict(os.environ, {"PEXELS_API_KEY": ""}):
                self.assertEqual(await stock.discover(self.assets, "pexels", "sea"), "missing_key")
                call.assert_not_called()
            self.assertEqual(await stock.discover(self.assets, "pexels", "sea"), "failed")
            self.assertFalse(self.assets.exists())

    async def test_refuse_weak(self):
        with (
            patch.object(stock, "request", AsyncMock(side_effect=[fixture("pexels"), b"0000ftypdata"])),
            patch.object(stock, "encode", return_value=(b"clip", dict(state="soft", motion=True))),
        ):
            self.assertEqual(await stock.discover(self.assets, "pexels", "wave"), "no_match")
            self.assertFalse(self.assets.exists())
