import tempfile
import unittest
import wave
from pathlib import Path

from agents.production.emphasis import clock, highlighted, phrases
from agents.production.kinetic import camera_box


class EmphasisTests(unittest.TestCase):
    def test_pause_anchors_and_monotonic_timing(self):
        levels = [1000] * 88 + [0] * 24 + [1000] * 88
        groups = phrases("a b c d e f".split(), levels)
        self.assertEqual(groups, [(0, 100, 0, 3), (100, 200, 3, 6)])
        for length in (2, 35, 80, 216, 601):
            groups = phrases(["AI"] * 18, [0] * length)
            time = word = 0
            for a, b, i, j in groups:
                self.assertEqual((time, word), (a, i))
                self.assertGreater(b, a)
                self.assertGreater(j, i)
                time, word = b, j
            self.assertEqual((time, word), (length, 18))

    def test_ass_escapes_markup_preserves_boundaries(self):
        with tempfile.TemporaryDirectory() as folder:
            audio = Path(folder) / "voice.wav"
            with wave.open(str(audio), "wb") as src:
                src.setparams((1, 2, 22050, 0, "NONE", ""))
                src.writeframes(bytes(2 * 22050))
            text = "1\n00:00:00,000 --> 00:00:01,000\nGiữ chữ\n{\\pos(1,2)} ổn định.\n"
            result, count = highlighted(text, audio)
            synced, n = highlighted(text, audio, {0: [(0, 37, 0, 1), (37, 100, 1, 5)]})
            self.assertEqual(n, 2)
            self.assertEqual(synced.count(r"\t(0,90,"), 2)
            self.assertIn("0:00:00.37", synced)
            self.assertNotIn(r"\pos", result)
            self.assertIn(r"\N", result)
            rows = [row.split(",", 3) for row in result.splitlines() if row.startswith("Dialogue:")]
            self.assertEqual(len(rows), count)
            self.assertEqual(rows[0][1], "0:00:00.00")
            self.assertEqual(rows[-1][2], "0:00:01.00")
            self.assertEqual(clock(360123), "1:00:01.23")

    def test_alignment_rejects_unreliable_boundaries(self):
        from agents.production.alignment import intervals

        self.assertEqual(intervals(([0, 42], 0.8), 2, 100), [(0, 42, 0, 1), (42, 100, 1, 2)])
        self.assertEqual(
            intervals(([0, 24, 28, 52], 0.8), 4, 80), [(0, 24, 0, 1), (24, 52, 1, 3), (52, 80, 3, 4)]
        )
        self.assertEqual(intervals(([0, 24, 28, 29], 0.8), 4, 80), [])
        self.assertEqual(intervals(([0, 24, 24], 0.8), 3, 80), [])
        self.assertEqual(intervals(([0, 44, 24], 0.8), 3, 80), [])
        for starts, score in [
            ([0, 1], 0.8),
            ([0, 45], 0.1),
            ([0], 0.8),
            ([0, 101], 0.9),
            ([0, 40], float("nan")),
        ]:
            self.assertEqual(intervals((starts, score), 2, 100), [])

    def test_worker_timeout_and_partial_fallback(self):
        import subprocess
        from unittest.mock import patch

        from agents.production.alignment import align

        text = "1\n00:00:00,000 --> 00:00:01,000\nAI vui\n\n2\n00:00:01,000 --> 00:00:02,000\nXin chào"
        with patch.object(Path, "is_file", return_value=True), patch("subprocess.run") as run:
            run.return_value.stdout = b"[[[0,40],0.7],null]"
            matches, status = align(text, Path("voice.wav"))
            self.assertEqual((list(matches), status), ([0], "partial"))
            run.side_effect = subprocess.TimeoutExpired("worker", 10)
            self.assertEqual(align(text, Path("voice.wav")), ({}, "timeout"))

    def test_camera_overscan(self):
        for i in range(2):
            for layout in ("detail", "focus"):
                for frame in range(91):
                    x, y, right, bottom = camera_box(frame / 90, i, layout, 3)
                    self.assertTrue(0 <= x < right <= 1540 and 0 <= y < bottom <= 1250)
                    self.assertAlmostEqual((right - x) / (bottom - y), 850 / 665)
