import audioop
import tempfile
import unittest
import wave
from pathlib import Path

from PIL import ImageChops

from agents.production.effects import whooshes
from agents.production.kinetic import sculpture
from agents.production.quality import motion_stats


class RenderQuality(unittest.TestCase):
    def test_sparse_effects(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "effects.wav"
            self.assertEqual(whooshes(path, [{"start": x} for x in (0, 1, 2, 3, 7)]), 2)
            with wave.open(str(path), "rb") as src:
                rate = src.getframerate()
                self.assertEqual(audioop.max(src.readframes(rate // 2), 2), 0)
                peak = audioop.max(src.readframes(rate), 2)
                self.assertTrue(0 < peak < 4200)
                self.assertEqual(audioop.max(src.readframes(rate * 4), 2), 0)

    def test_static_run_and_spike(self):
        stats = motion_stats([0, 1] + [0.01] * 30 + [65, 0.01], 30)
        self.assertEqual(stats["longest_static_ms"], 1000)
        self.assertEqual(stats["near_static_pairs"], 31)
        self.assertEqual(stats["max_luma_delta"], 65)

    def test_secondary_illustrations_move(self):
        for layout in ("steps", "question", "focus", "contrast", "detail"):
            a, b = [sculpture(layout, t, t / 4, [], True).convert("RGB") for t in (2, 3)]
            self.assertIsNotNone(ImageChops.difference(a, b).getbbox())
