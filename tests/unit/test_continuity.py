import unittest
from unittest.mock import patch

from PIL import Image, ImageChops, ImageDraw

from agents.production.continuity import bridge, movement, plan
from agents.production.kinetic import frames


class Plate:
    motion_span = None

    def __init__(self, color):
        self.pic = Image.new("RGB", (128, 72), color)

    def frame(self, p):
        return self.pic.copy()


class ContinuityTests(unittest.TestCase):
    def test_motion(self):
        a = Image.new("RGB", (96, 54))
        self.assertEqual(movement(a, a), (0, 0))
        ImageDraw.Draw(a).rectangle((21, 10, 53, 38), fill="white")
        self.assertEqual(movement(a, ImageChops.offset(a, 3, -1)), (3, -1))

    def test_grade_limits(self):
        a = Image.new("RGB", (128, 72), (80, 110, 160))
        for dx in [-4, 0, 4]:
            for dy in [-2, 0, 2]:
                edge = dict(side="entry", dx=dx, dy=dy, rgb=[0, 100, 255])
                self.assertEqual(bridge(a, edge, 0, True), a)
                self.assertEqual(bridge(a, edge, 1, False), a)
                self.assertEqual(bridge(a, edge, 1, True).getpixel((0, 0)), (66, 108, 174))

    def test_no_placeholder_bleed(self):
        rows = [dict(start=i, end=i + 1, media_kind=k) for i, k in enumerate(["photo", "video", "photo"])]
        edge = dict(dx=0, dy=0, rgb=[0, 0, 0])
        with patch(
            "agents.production.continuity.profile", return_value=dict(entry=edge.copy(), exit=edge.copy())
        ):
            cuts = plan(rows, [("clip", 1, 1, 0, 20)], "ffmpeg")
        self.assertEqual([e["frames"] for e in cuts.values()], [5, 5])
        output = list(frames(rows, [Plate("red"), Plate("green"), Plate("blue")]))
        self.assertEqual(len(output), 90)
        for i in range(23, 37):
            self.assertEqual(output[i].getpixel((0, 0)), (255, 0, 0))
            self.assertEqual(output[i + 30].getpixel((0, 0)), (0, 0, 255))

    def test_centered_uses_only_clean_handles(self):
        from pathlib import Path

        rows = [
            dict(start=i, end=i + 1, media_kind=k, source_seconds=4)
            for i, k in enumerate(["graphic", "video", "graphic"])
        ]
        edge = dict(dx=1, dy=0, rgb=[30, 40, 45])
        with (
            patch(
                "agents.production.continuity.profile", return_value=dict(entry=edge.copy(), exit=edge.copy())
            ),
            patch.object(Path, "read_bytes", return_value=b"mock"),
            patch("services.media.vision.peak_change", side_effect=[4, 51]),
        ):
            cuts = plan(rows, [(Path("clip"), 1, 1, 1, 4)], "ffmpeg")
        self.assertEqual(cuts[30]["extra"], 6)
        self.assertEqual(cuts[30]["frames"], 12)
        self.assertEqual(cuts[60]["extra"], 0)
        self.assertEqual(cuts[60]["frames"], 7)

    def test_adjacent_videos_keep_their_existing_transition(self):
        rows = [dict(start=i, end=i + 1, media_kind="video") for i in range(2)]
        with patch("agents.production.continuity.profile", return_value={"entry": {}, "exit": {}}):
            self.assertEqual(plan(rows, [("a", 0, 1, 0, 1), ("b", 1, 1, 0, 1)], "ffmpeg"), {})

    def test_probe_failure(self):
        with patch("agents.production.continuity.profile", side_effect=OSError()):
            self.assertFalse(
                plan([dict(start=0, end=1), dict(start=1, end=2)], [("clip", 0, 1, 0, 0)], "ffmpeg")
            )
