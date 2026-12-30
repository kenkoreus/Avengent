import unittest

from PIL import ImageChops

from agents.production import motion_art
from tools.review_local import shot_notes


def stage(visual, excerpt, previous=None, strategy="graphic"):
    shot = dict(
        visual=visual,
        excerpt=excerpt,
        asset=dict(strategy=strategy),
        start=0,
        end=3,
        cut_at=0,
        intent="diagram",
    )
    motion_art.stage_shots([shot], previous)
    return shot


class GraphicReviewTests(unittest.TestCase):
    def test_new_actions_render_distinct_frames(self):
        for cue, action in [
            ("Bụi kết tụ", "cluster"),
            ("Falling grains", "fall"),
            ("Bọt khí nổi lên", "rise"),
        ]:
            shot = stage("Mặt cắt", cue)
            name = shot["motif"]
            self.assertEqual(name.split(":")[1], action)
            frames = [motion_art.render(name, p, p * 3, False) for p in (0.25, 0.75)]
            self.assertIsNotNone(ImageChops.difference(*frames).getbbox())

    def test_repair_across_scenes(self):
        result = stage("network", "A gear turns inside the gearbox", "network")
        self.assertEqual(result["motif"], "drive")
        self.assertEqual(result["graphic_review"]["reason"], "alternate_subject")
        repeated = stage("network", "network", "network")
        self.assertIn("cảnh lặp", shot_notes(dict(shots=[repeated]))[0]["actual"])

    def test_preserve_explicit_or_unrelated_media(self):
        shot = stage("orbit", "diffusion")
        self.assertIn(":orbit:", shot["motif"])
        self.assertEqual(shot["graphic_review"]["reason"], "review_conflict")
        self.assertNotIn("graphic_review", stage("sky", "diffusion", strategy="video"))
        self.assertEqual(stage("sky", "Không ngưng tụ")["motif"], "sky")
        self.assertEqual(stage("sky", "diffusion and orbit")["motif"], "sky")
