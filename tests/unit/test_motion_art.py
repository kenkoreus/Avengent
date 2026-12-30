import unittest
from unittest.mock import patch

from PIL import Image, ImageChops

from agents.production import motion_art
from agents.production.kinetic import Composition, cut, frames


class MotionArt(unittest.TestCase):
    def test_depth_and_endpoints(self):
        self.assertEqual([motion_art.ease(p) for p in (-1, 0, 1, 2)], [0, 0, 1, 1])
        self.assertLess(motion_art.ease(0.1), 0.02)
        self.assertGreater(motion_art.camera(0.9, 2), motion_art.camera(0.9, 0.25))
        for name in motion_art.CUES:
            with self.subTest(name):
                a = motion_art.render(name, 0.2, 0.8, False)
                b = motion_art.render(name, 0.7, 2.8, False)
                self.assertEqual(a.size, (1920, 1080))
                self.assertIsNotNone(ImageChops.difference(a, b).getbbox())

    def test_shared_clock(self):
        shots = [dict(start=i, end=i + 1, layout="focus", visual="Network") for i in range(2)]
        motion_art.stage_shots(shots)
        comps = [Composition(s, i, 2, textless=True) for i, s in enumerate(shots)]
        with patch.object(motion_art, "render", side_effect=lambda name, p, t, v: t):
            times = list(frames(shots, comps))
        self.assertEqual(times, [i / 30 for i in range(60)])
        other = [dict(visual="unrelated", start=0, end=1, layout="focus")]
        motion_art.stage_shots(other)
        self.assertNotIn("motif", other[0])

    def test_photo_priority_and_cut_edges(self):
        shot = dict(start=0, end=3, layout="steps", visual="Bánh răng")
        image = Image.new("RGB", (640, 360), "red")
        self.assertIsNone(Composition(shot, 0, 1, image, textless=True).motif)
        self.assertEqual(motion_art.motif(shot), "drive")
        black = Image.new("RGB", (128, 72), "black")
        white = Image.new("RGB", black.size, "white")
        for name in ("sky", "rail", "leaf", "sound"):
            c = Composition(dict(shot, motif=name), 0, 1, textless=True)
            self.assertEqual(cut(black, white, 0, c, 1), black)
            self.assertEqual(cut(black, white, 1, c, 1), white)
            self.assertNotEqual(cut(black, white, 0.5, c, 1), white)
