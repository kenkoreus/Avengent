import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agents.production.critic import compare_queries, issue
from agents.production.pacing import cuts
from agents.production.perception import audit, consensus, portrait, similar
from agents.production.storyboard import save
from services.media import vision
from workflows.critic import eligible, improve, read


class Perception(unittest.TestCase):
    def test_multi_frame(self):
        self.assertEqual(consensus([[0.1, 0.5, 0.2]], 1), [[0.2]])
        for data in [[[1]], [[1, 2, float("nan")]]]:
            with self.assertRaises(ValueError):
                consensus(data, 1)

    def test_appearance(self):
        dark = portrait(bytes(vision.FRAME))
        white = portrait(bytes([255]) * vision.FRAME)
        self.assertTrue(similar(dark, dark))
        self.assertFalse(similar(dark, white))
        self.assertLess(dark[0], 50)

    def test_pause(self):
        self.assertEqual(cuts(0, 10, ["Xong.", "Tiếp"], [5.8])[1], (5.8, "pause"))
        self.assertEqual(cuts(0, 10, ["Mở", "đầu"], [5.8])[1], (5, "phrase"))

    def test_confidence(self):
        slots = [
            dict(asset=True, narration=t, key=str(i), shot=dict(start=i * 4, end=i * 4 + 4))
            for i, t in enumerate(["Bầu trời", "Đường phố"])
        ]
        with (
            patch(
                "agents.production.perception.frame",
                side_effect=[bytes([k]) * vision.FRAME for k in [10] * 3 + [180] * 3] * 2,
            ),
            patch.object(vision, "available", return_value=True),
            patch.object(vision, "multilingual", return_value=True),
            patch.object(vision, "aesthetic_available", return_value=False),
            patch.object(vision, "scores") as score,
        ):
            score.return_value = [[0.1] * 3 + [0.3] * 3, [0.3] * 3 + [0.1] * 3]
            report, flags = audit(None, slots, issue, compare_queries)
            self.assertEqual(score.call_args.args[0], dict(narration=["Bầu trời", "Đường phố"]))
            self.assertEqual(report["frames_checked"], 6)
            self.assertTrue(eligible(flags[0]))
            score.return_value[1][0] = 0.11
            _, flags = audit(None, slots, issue, compare_queries)
            self.assertFalse(eligible(flags[0]))

    def test_two_trials(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch("workflows.critic.storyboard", return_value=(None, {})),
            patch("workflows.critic.propose") as propose,
            patch("workflows.critic.render") as render,
        ):
            root = Path(tmp)
            orig, a, b = [root / x for x in ("orig", "a", "b")]
            for i, path in enumerate([orig, a, b]):
                path.mkdir()
                save(path / "storyboard.json", {})
                save(path / "quality.json", dict(warnings={}))
                save(
                    path / "critic.json",
                    dict(
                        technical_score=96 + i,
                        semantic_check="scored",
                        frames_checked=3,
                        issues=[] if i else [issue("repeat", 1, "1")],
                    ),
                )
            save(root / "current.json", dict(id="orig", status="pending"))
            propose.side_effect = [(1, 1, dict(file=k)) for k in ("x", "y")]
            render.side_effect = [a, b]
            self.assertEqual(improve((), orig, "demo", False, True), b)
            self.assertEqual(read(root, "current.json")["status"], "pending")
            self.assertEqual(len(read(orig, "repair.json")["attempts"]), 2)
            improve((), orig, "demo", False, True)
            self.assertEqual(render.call_count, 2)
