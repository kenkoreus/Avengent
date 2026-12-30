import tempfile
import unittest
import wave
from pathlib import Path

from agents.production.director import direct, direction
from agents.production.pacing import cuts, pauses


class Pacing(unittest.TestCase):
    def test_wave(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "voice.wav"
            self.assertEqual(pauses(path), [])
            with wave.open(str(path), "wb") as out:
                out.setparams((1, 2, 48000, 0, "NONE", ""))
                out.writeframes(b"\x01\x04" * 192000 + bytes(19200) + b"\x01\x04" * 230400)
            self.assertEqual(pauses(path), [4.1])
            plan = direct(
                [dict(start=0, end=9, text="One two three four. Five six seven eight nine.")],
                quiet=pauses(path),
            )
            a, b = plan["scenes"][0]["shots"]
            self.assertEqual(a["end"], b["start"])
            self.assertEqual(b["start"], 4.1)
            self.assertEqual(b["cut_at"], "pause")
            self.assertEqual(a["asset"]["query"], "")

    def test_missing_wave_keeps_old_grid(self):
        scene = dict(start=0, end=10, text="One two three four. Five six seven eight nine ten.")
        second = direct([scene])["scenes"][0]["shots"][1]
        self.assertEqual((second["start"], second["cut_at"]), (5, "grid"))
        self.assertEqual(direct([scene], quiet=[])["scenes"][0]["shots"][1]["start"], 4)

    def test_reserve_space(self):
        for n in range(2, 35):
            for d in [3 * n, 4.5 * n, 6 * n]:
                points = cuts(10, 10 + d, ["word " * 50] + ["end"] * (n - 1), list(range(250)))
                self.assertEqual(points[-1][0], 10 + d)
                for (a, _), (b, _) in zip(points, points[1:]):
                    self.assertTrue(3 <= b - a <= 6)

    def test_cues(self):
        for idea, expected in [
            ("Thao tác gấp giấy", "video"),
            ("Cận cảnh vải", "photo"),
            ("Sơ đồ dòng tiền", "graphic"),
            ("Quay chậm [photo: coastal cliffs]", "photo"),
            ("Thao tác [graphic]", "graphic"),
            ("Footage https://example.org", "graphic"),
        ]:
            self.assertEqual(direction(idea, "focus", "Private phrase")[1].strategy, expected)

    def test_clauses_without_pause(self):
        result = cuts(2, 12, ["a b c d", "e f g h i j"], [3, 7])
        self.assertEqual(result[1], (6, "phrase"))
