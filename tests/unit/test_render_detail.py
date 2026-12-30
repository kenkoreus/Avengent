import unittest

from PIL import Image

from agents.production.editor import video_options
from agents.production.kinetic import full_frame
from agents.production.quality import blur_summary


class RenderDetailTests(unittest.TestCase):
    def test_profiles(self):
        for height, rate in [(1080, "10M"), (1440, "16M")]:
            options = video_options(height)
            self.assertEqual(options[options.index("-b:v") + 1], rate)

    def test_small_picture_keeps_inset(self):
        image = Image.new("RGB", (640, 360), "white")
        image.paste("red", (0, 0, 640, 40))
        result = full_frame(image)
        self.assertEqual(result.size, (1920, 1080))
        self.assertEqual(result.getpixel((960, 280)), (255, 0, 0))

    def test_blur_samples(self):
        report = blur_summary(b"lavfi.blur=nan\nlavfi.blur=6.0\nlavfi.blur=10.0\n")
        self.assertEqual(report, dict(samples=2, median_edge_px=8, soft_samples=1))
        self.assertIsNone(blur_summary(b"")["median_edge_px"])


class SourceQualityTests(unittest.TestCase):
    def test_relevance_before_resolution(self):
        from agents.production.commons import rank_choices

        low = dict(title="River boat", width=1280, height=720)
        hd = dict(title="River boat", width=1920, height=1080)
        uhd = dict(title="River boat", width=3840, height=2160)
        unrelated = dict(title="Mountain", width=3840, height=2160)
        self.assertEqual(rank_choices([low, unrelated, hd, uhd], "River boat"), [uhd, hd, low])

    def test_soft_and_sharp(self):
        from unittest.mock import patch

        from services.media.vision import inspect_source

        sharp = Image.new("RGB", (224, 224))
        for i in range(0, 224, 8):
            sharp.paste("white", (i, 0, i + 4, 224))
        with patch(
            "services.media.vision.sample", side_effect=[sharp.tobytes(), bytes(224 * 224 * 3), ValueError()]
        ):
            self.assertEqual(inspect_source(b"", False, 2)["state"], "ok")
            self.assertEqual(inspect_source(b"", False, 2)["state"], "soft")
            self.assertEqual(inspect_source(b"", False, 2)["state"], "unavailable")
