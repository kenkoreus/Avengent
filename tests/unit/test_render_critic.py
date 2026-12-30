import unittest
from unittest.mock import patch

from agents.production.critic import better, issue
from agents.production.perception import graphic_audit
from workflows.critic import propose


def graphic(i):
    return dict(
        scene=i,
        number=1,
        key=str(i),
        pinned=False,
        asset=None,
        narration="rising bubbles",
        shot=dict(start=i, end=i + 1, engine="kinetic-1", motif="sky", asset=dict(strategy="graphic")),
    )


class RenderCriticTests(unittest.TestCase):
    @patch("agents.production.perception.frame")
    def test_compare_graphics(self, frame):
        frame.return_value = bytes(224 * 224 * 3)
        slots = [graphic(1), graphic(1), graphic(2), dict(graphic(3), pinned=True)]
        report, flags = graphic_audit(None, slots, issue)
        self.assertEqual(report["frames"], 9)
        self.assertEqual([(f["code"], f["slot"]) for f in flags], [("graphic_repeat", "2")])
        frame.side_effect = OSError
        report, flags = graphic_audit(None, slots, issue)
        self.assertTrue(report["failed"])
        self.assertFalse(flags)

    @patch("workflows.critic.media_slots")
    def test_graphic_trial(self, slots):
        slots.return_value = [graphic(2)]
        flags = [issue("graphic_repeat", 2, "2")]
        result = propose(None, {}, flags)
        self.assertEqual(result, (2, 1, dict(graphic_motif="diagram:rise:right:sea")))
        self.assertIsNone(propose(None, {}, flags, {"diagram:rise:right:sea"}))
        slots.return_value[0]["shot"]["motion_span"] = [2, 5]
        self.assertIsNone(propose(None, {}, flags))

    @patch("workflows.critic.choose_local")
    @patch("workflows.critic.media_slots")
    def test_skip_unrepairable(self, slots, choose):
        slots.return_value = [
            dict(graphic(i), asset=dict(origin="library", selection="metadata")) for i in (1, 2)
        ]
        choose.side_effect = [0, 1]
        result = propose(None, {}, [issue("freeze", 1, "1"), issue("soft", 1, "1"), issue("repeat", 2, "2")])
        self.assertEqual(result[:2], (2, 1))
        self.assertEqual(choose.call_count, 2)

    def test_no_aesthetic_regression_or_incomplete_check(self):
        old = dict(
            technical_score=98,
            semantic_check="scored",
            frames_checked=3,
            graphics=dict(checked=2),
            aesthetic_score=96,
            issues=[issue("graphic_repeat", 2, "2")],
        )
        new = dict(old, issues=[])
        self.assertTrue(better(old, new))
        self.assertFalse(better(old, dict(new, aesthetic_score=60)))
        self.assertFalse(better(old, dict(new, graphics=dict(checked=1))))
