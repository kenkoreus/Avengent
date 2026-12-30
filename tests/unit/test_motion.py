import unittest

from PIL import Image

from agents.production.motion import FPS, timing, transition
from core.exceptions import InvalidAction


class MotionTests(unittest.TestCase):
    def test_frame_budget_and_cut_centres(self):
        rows = [{"end": t} for t in (0.05, 3.48, 5.364, 78.125, 300)]
        frames = 0
        for i, (hold, steps) in enumerate(timing(rows)):
            self.assertGreaterEqual(hold, 1)
            if i:
                self.assertEqual(frames + steps // 2, round(rows[i - 1]["end"] * FPS))
            frames += hold + steps
        self.assertEqual(frames, 300 * FPS)
        self.assertEqual(timing(rows)[-1][1], 18)
        with self.assertRaises(InvalidAction):
            timing([{"end": 0.001}])

    def test_no_dip_to_black(self):
        before = Image.new("RGB", (1920, 1080), "#0c1827")
        after = before.copy()
        before.paste("white", (110, 300, 220, 400))
        after.paste("white", (110, 600, 220, 700))
        for step in (0, 0.25, 0.5, 0.75, 1):
            pic = transition(before, after, step, True)
            self.assertEqual(pic.getpixel((20, 20)), (12, 24, 39))
            self.assertFalse(pic.getpixel((150, 350))[0] > 12 and pic.getpixel((150, 650))[0] > 12)
        self.assertEqual(pic.getpixel((150, 650)), (255, 255, 255))

    def test_counter_scroll_does_not_blend_digits(self):
        before = Image.new("RGB", (1920, 1080), "red")
        after = Image.new("RGB", before.size, "blue")
        mid = transition(before, after, 0.48, True)
        self.assertEqual(mid.getpixel((1450, 480)), (255, 0, 0))
        self.assertEqual(mid.getpixel((1450, 560)), (0, 0, 255))
        self.assertEqual(transition(before, after, 0.5, False).getpixel((1450, 480)), (127, 0, 127))
