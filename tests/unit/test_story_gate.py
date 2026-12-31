import unittest

from agents.content.idea_nli import rerank
from tools.story_acceptance import CHALLENGE, gate


class GateTests(unittest.TestCase):
    def test_minimum_recall_and_precision(self):
        for hits, wrong, other, expected in [
            (19, 0, [], True),
            (19, 1, [], True),
            (18, 0, [], False),
            (20, 1, [(1, 4)], False),
        ]:
            result = gate([dict(matches=hits, misses=20 - hits, false_controls=wrong, other_pairs=other)])
            self.assertEqual(result["passed"], expected)
        self.assertFalse(gate([])["passed"])

    def test_inference_and_contradictions(self):
        claims = [dict(scene=i + 1, text=t) for i, t in enumerate(CHALLENGE[0])]
        quality = dict(claims=claims, score=62)

        def score(request, frames):
            if "pairs" in request:
                return [
                    [0.9, 0.08, 0.02] if CHALLENGE[0][2] not in pair else [0.1, 0.1, 0.8]
                    for pair in request["pairs"]
                ]
            return [[1, 0.75, 0.93], [0.75, 1, 0.53], [0.93, 0.53, 1]]

        rerank(quality, score)
        self.assertEqual([p["scenes"] for p in quality["idea_pairs"]], [[1, 2]])
        self.assertEqual(quality["score"], 62)

    def test_invalid_prediction(self):
        quality = dict(claims=[dict(scene=i + 1, text=t) for i, t in enumerate(CHALLENGE[0])])
        with self.assertRaises(ValueError):
            rerank(quality, lambda request, frames: [] if "pairs" in request else [[1] * 3] * 3)
