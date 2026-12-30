import unittest
from unittest.mock import patch

from services.media import vision
from services.media.context import contrast, prompt_for


def slot(i, scene=1):
    return dict(
        key=str(i),
        scene=scene,
        number=i,
        narration=f"line{i}",
        shot=dict(start=i * 4, asset=dict(strategy="video", query=f"term{i}")),
    )


class ContextTests(unittest.TestCase):
    def test_context_is_local_and_bounded(self):
        slots = [slot(i) for i in range(1, 10)]
        p = prompt_for(slots[1], slots)
        self.assertEqual(p["narration"][0], "line1 line2")
        self.assertEqual(len(p["hints"]), 6)
        slots[0]["scene"] = 2
        slots[2]["shot"]["asset"]["strategy"] = "graphic"
        p = prompt_for(slots[1], slots)
        self.assertEqual(p["narration"][0], "line2")
        self.assertNotIn("term3", p["hints"])

    def test_generic_and_specific(self):
        scores, _ = contrast([[0.3, 0.29], [0.32, 0.12], [0.25, 0.25], [0.23, 0.19]], 2)
        self.assertGreater(scores[1], scores[0])
        with self.assertRaises(ValueError):
            contrast([[0.3]], 2)

    def test_single_candidate_requires_consensus(self):
        items = [(dict(kind="video"), b"a")]
        p = prompt_for(slot(1), [slot(1), slot(2)])
        rows = [[0.15] * 3, [0.26] * 3, [0.16] * 3, [0.25] * 3]
        with (
            patch.object(vision, "available", return_value=True),
            patch.object(vision, "sample", return_value=bytes(vision.FRAME * 3)),
            patch.object(vision, "evaluate", return_value=(rows, None)),
        ):
            self.assertEqual(vision.choose(items, p, 4)[1], "context_conflict")
            rows[3][2] = 0.16
            (result, _), status = vision.choose(items, p, 4)
            self.assertEqual(status, "scored")
            self.assertEqual(result["vision"]["competing_shots"], 1)

    def test_black_frame(self):
        with (
            patch.object(
                vision, "sample", return_value=bytes(vision.FRAME) + bytes([120]) * vision.FRAME * 2
            ),
            patch.object(vision, "peak_change", return_value=2),
            patch.object(vision, "edge_score", return_value=3),
        ):
            self.assertEqual(vision.inspect_source(b"", True, 4)["state"], "clipped")
