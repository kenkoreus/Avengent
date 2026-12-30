import unittest

from PIL import ImageChops

from agents.production import diagrams, motion_art
from agents.production.director import direct
from tools.demo_diagrams import SCENES


class DiagramTests(unittest.TestCase):
    def test_end_to_end_planning(self):
        expected = ["orbit", "sieve", "diffuse", "converge", "diverge", "ripple"]
        for (text, cue), mode in zip(SCENES, expected, strict=True):
            row = dict(start=0, end=4, text=text, visual=f"{cue} [graphic]")
            shots = direct([row])["scenes"][0]["shots"]
            motion_art.stage_shots(shots)
            name = shots[0]["motif"]
            self.assertTrue(diagrams.valid(name))
            self.assertEqual(name.split(":")[1], mode)
            a = motion_art.render(name, 0.25, 1, False)
            b = motion_art.render(name, 0.75, 3, False)
            self.assertIsNotNone(ImageChops.difference(a, b).getbbox())
            self.assertEqual(a.size, (1920, 1080))

    def test_new_topics(self):
        self.assertEqual(
            diagrams.infer("Gold particles moving through a vertical sieve"), "diagram:sieve:down:amber"
        )
        self.assertEqual(diagrams.infer("Chùm sáng hội tụ sang trái"), "diagram:converge:left:sea")
        self.assertIsNone(diagrams.infer("Không khuếch tán"))
        self.assertIsNone(diagrams.infer("Orbit and diffusion"))
        self.assertFalse(diagrams.valid("diagram:orbit:left:sea;exec"))
        self.assertIsNone(motion_art.motif(dict(asset=dict(strategy="photo"), visual="diffusion")))

    def test_directions_do_not_merge(self):
        shots = [
            dict(start=i, end=i + 1, visual=cue, asset=dict(strategy="graphic"))
            for i, cue in enumerate(["diffusion", "diffusion", "diffusion màu cam"])
        ]
        motion_art.stage_shots(shots)
        self.assertEqual(shots[0]["motion_span"], [0, 2])
        self.assertNotIn("motion_span", shots[2])
