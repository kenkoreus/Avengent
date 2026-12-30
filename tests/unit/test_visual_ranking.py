import unittest
from unittest.mock import patch

from PIL import Image, ImageDraw

from agents.production.critic import better, issue
from agents.production.kinetic import focus_point, photo_box
from services.media import vision


class Ranking(unittest.TestCase):
    def test_focus(self):
        img = Image.new("RGB", (320, 180))
        self.assertEqual(focus_point(img), (0.5, 0.5))
        draw = ImageDraw.Draw(img)
        for x in range(235, 300, 6):
            draw.line((x, 30, x, 140), fill="white", width=2)
        fx, fy = focus_point(img)
        self.assertGreater(fx, 0.65)
        boxes = [photo_box(i / 100, (fx, fy), 4, False) for i in range(101)]
        for x, y, right, bottom in boxes:
            self.assertTrue(0 <= x < right <= 1920 and 0 <= y < bottom <= 1080)
            self.assertAlmostEqual((1920 * fx - x) / (right - x), fx)
            self.assertAlmostEqual((1080 * fy - y) / (bottom - y), fy)
        self.assertLess(boxes[1][0], 0.01)
        self.assertLess(boxes[-1][0] - boxes[-2][0], 0.01)

    def test_aesthetic_guard(self):
        old = dict(
            technical_score=95,
            semantic_check="scored",
            frames_checked=3,
            laion=5,
            issues=[issue("repeat", 1, "1")],
        )
        self.assertFalse(better(old, dict(old, laion=4, issues=[])))
        self.assertTrue(better(old, dict(old, laion=4.9, issues=[])))

    def test_semantic_shortlist(self):
        pool = [(dict(kind="image", page_id=i), b"") for i in range(3)]
        with (
            patch.object(vision, "available", return_value=True),
            patch.object(vision, "sample", return_value=bytes(vision.FRAME)),
            patch.object(
                vision, "evaluate", return_value=([[0.29, 0.28, 0.15], [0.20, 0.21, 0.12]], [3, 6, 10])
            ),
        ):
            (winner, _), status = vision.choose(pool, dict(narration=["Lời thoại"], hints=["river"]), 4)
        self.assertEqual(status, "scored")
        self.assertEqual(winner["page_id"], 1)
        self.assertEqual(winner["vision"]["laion"], 6)
