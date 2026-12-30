import subprocess
import unittest
from unittest.mock import patch

from services.media import vision


class Vision(unittest.TestCase):
    def setUp(self):
        self.items = [(dict(kind="video", page_id=i), bytes([i])) for i in (1, 2)]

    def test_temporal_mean_beats_single_strong_frame(self):
        with (
            patch.object(vision, "available", return_value=True),
            patch.object(vision, "sample", return_value=bytes(vision.FRAME * 3)),
            patch.object(vision, "scores", return_value=[[0.5, 0.05, 0.05, 0.28, 0.29, 0.30]]),
        ):
            (winner, body), state = vision.choose(self.items, "river paddling", 3)
        self.assertEqual((winner["page_id"], body, state), (2, bytes([2]), "scored"))
        self.assertEqual(winner["vision"]["frames"], 3)
        self.assertAlmostEqual(winner["vision"]["similarity"], 0.29)
        self.assertNotIn("vision", self.items[1][0])

    def test_fallback(self):
        with patch.object(vision, "available", return_value=False):
            self.assertEqual(vision.choose(self.items, "test", 3), (self.items[0], "unavailable"))
        with (
            patch.object(vision, "available", return_value=True),
            patch.object(vision, "sample", return_value=bytes(vision.FRAME)),
            patch.object(
                vision,
                "scores",
                side_effect=[[[float("nan"), 0]], [[1]], subprocess.TimeoutExpired("worker", 40)],
            ),
        ):
            for _ in range(3):
                self.assertEqual(vision.choose(self.items, "test", 3), (self.items[0], "failed"))
