import unittest
from unittest.mock import Mock

from PIL import Image, ImageChops

from agents.production.kinetic import Composition, cut, frames, sweep
from agents.production.motion import FPS


class KineticTests(unittest.TestCase):
    def test_templates_move_between_cuts(self):
        for layout in ("steps", "contrast", "question", "timeline", "detail", "focus"):
            with self.subTest(layout=layout):
                shot = dict(start=0, end=4, layout=layout, title="Mốc 1990 và 2020")
                composition = Composition(shot, 0, 1)
                mid = composition.frame(0.47)
                later = composition.frame(0.73)
                self.assertEqual(mid.size, (1920, 1080))
                delta = ImageChops.difference(mid, later)
                self.assertTrue(delta.crop((1080, 175, 1880, 800)).getbbox())
                self.assertFalse(delta.crop((0, 850, 1920, 1080)).getbbox())

    def test_soft_front_advances_without_hard_steps(self):
        old = Image.new("RGB", (192, 108), "black")
        new = Image.new("RGB", old.size, "white")
        for layout, photo in [("question", False), ("focus", False), ("detail", True)]:
            scene = Mock(layout=layout, photo=photo, accent="#888888")
            for index in (1, 2):
                previous = old
                for i in range(21):
                    frame = cut(old, new, i / 20, scene, index)
                    self.assertIsNone(ImageChops.subtract(previous, frame).getbbox())
                    if i == 10:
                        self.assertGreater(len(frame.getcolors()), 10)
                    previous = frame
                self.assertIsNone(ImageChops.difference(previous, new).getbbox())

    def test_alternating_layouts_rotate_independently(self):
        from agents.production.kinetic import GraphicSequence

        sequence = GraphicSequence()
        scenes = [
            Composition(
                dict(start=0, end=3, title="A short headline", layout=layout), i, 6, sequence=sequence
            )
            for i, layout in enumerate(["focus", "detail"] * 3)
        ]
        self.assertNotEqual(scenes[0].variant, scenes[2].variant)
        self.assertNotEqual(scenes[1].variant, scenes[3].variant)
        self.assertTrue(scenes[4].centered)
        self.assertFalse(scenes[5].centered)
        self.assertFalse(scenes[4].mirror)
        self.assertEqual(scenes[4].frame(0.4).size, (1920, 1080))

    def test_clean_illustrations_never_draw_letters_or_dates(self):
        from unittest.mock import patch

        with patch("PIL.ImageDraw.ImageDraw.text", side_effect=AssertionError("rendered text")):
            for layout in ("focus", "question", "timeline", "contrast", "steps", "detail"):
                for i in (0, 1):
                    shot = dict(start=0, end=3, title="1969 và 1989?", layout=layout)
                    self.assertEqual(Composition(shot, i, 2, textless=True).frame(0.5).size, (1920, 1080))
            photo = Image.new("RGB", (640, 360), "red")
            frame = Composition(shot, 0, 1, photo, textless=True).frame(0.5)
            self.assertEqual(frame.getpixel((0, 0)), (255, 0, 0))
            self.assertEqual(frame.getpixel((1919, 1079)), (255, 0, 0))

    def test_every_frame_accounted_for(self):
        rows = [dict(end=e) for e in (0.03, 0.43, 0.90, 1)]
        tiny = Image.new("RGB", (6, 6))
        sources = [Mock(frame=lambda _: tiny, accent="white") for _ in rows]
        self.assertEqual(len(list(frames(rows, sources))), FPS)

    def test_stationary_titles_and_moving_photo(self):
        src = Image.linear_gradient("L").convert("RGB")
        c = Composition(dict(start=0, end=5, layout="detail", title="Details"), 0, 1, src)
        left = c.frame(0.3)
        right = c.frame(0.9)
        diff = ImageChops.difference(left, right)
        self.assertTrue(diff.crop((1200, 400, 1800, 700)).getbbox())
        self.assertFalse(diff.crop((100, 200, 450, 800)).getbbox())
        for reverse in (True, False):
            self.assertIs(sweep(left, right, 0, "white", reverse), left)
            self.assertIs(sweep(left, right, 1, "white", reverse), right)
