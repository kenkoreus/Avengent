import unittest
from unittest.mock import patch

from agents.production.critic import better, issue
from agents.production.director import direct
from services.media import vision
from services.media.actions import evidence, phases


class ActionOrder(unittest.TestCase):
    def test_order(self):
        first = [0.30, 0.29, 0.26, 0.22, 0.19, 0.18, 0.16]
        second = first[::-1]
        self.assertEqual(evidence(first, second)["state"], "consistent")
        self.assertEqual(evidence(second, first)["state"], "reverse")
        self.assertEqual(evidence(first, first)["state"], "uncertain")
        self.assertEqual(evidence(first, [0.1] * 7)["state"], "uncertain")
        with self.assertRaises(ValueError):
            evidence([0.1, float("nan"), 0.3], [0.1] * 3)

    def test_split(self):
        text = "Người thợ cắt gỗ rồi ghép hai mảnh lại."
        self.assertIsNone(phases("Xong rồi."))
        self.assertIsNone(phases("Mở ra rồi lấy đồ rồi đóng lại."))
        for duration, expected in [(5, 1), (6, 2), (9, 2)]:
            shots = direct(
                [dict(text=text, visual="Cut | Join" if duration == 9 else "Cut", start=0, end=duration)],
                quiet=[],
            )["scenes"][0]["shots"]
            self.assertEqual(len(shots), expected)
            self.assertEqual(" ".join(s["excerpt"] for s in shots), text)
            if expected == 2:
                self.assertEqual(shots[1]["excerpt"], "rồi ghép hai mảnh lại.")
                self.assertEqual(shots[0]["end"], shots[1]["start"])

    def test_select_ordered_clip_only_in_shortlist(self):
        pool = [(dict(kind="video", page_id=i), b"x") for i in range(2)]
        rows = [
            [0.30] * 3 + [0.298] * 3,
            [0.1, 0.2, 0.3, 0.3, 0.2, 0.1],
            [0.3, 0.2, 0.1, 0.1, 0.2, 0.3],
            [0.3] * 6,
        ]
        with (
            patch.object(vision, "available", return_value=True),
            patch.object(vision, "sample", return_value=bytes(vision.FRAME * 3)),
            patch.object(vision, "evaluate", return_value=(rows, None)),
        ):

            def choose():
                return vision.choose(
                    pool, dict(narration=["step"], sequence=["open box", "close box"], hints=["box"]), 4
                )[0][0]

            winner = choose()
            self.assertEqual(winner["page_id"], 1)
            self.assertEqual(winner["vision"]["action_order"]["state"], "consistent")
            rows[0][3:] = [0.15] * 3
            self.assertEqual(choose()["page_id"], 0)

    def test_failed_check_not_improvement(self):
        old = dict(
            technical_score=100,
            frames_checked=3,
            semantic_check="scored",
            action_order={"1": {}},
            issues=[issue("order_uncertain", 1, "1")],
        )
        self.assertFalse(better(old, dict(old, issues=[], action_order={})))
        self.assertFalse(better(old, dict(old, issues=[], action_check_failed=True)))
