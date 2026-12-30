import unittest
from unittest.mock import patch

from agents.production.critic import better, compare_queries, inspect_slots, issue, subtitle_issues
from workflows.critic import propose


class CriticTests(unittest.TestCase):
    def test_motion_and_repeat(self):
        slots = [
            dict(key=str(i), shot=dict(start=i * 2, end=i * 2 + 2), asset=dict(file="a")) for i in range(2)
        ]
        flags = list(inspect_slots(slots, [0, 1, 45, 1, 1, 0, 0, 0], 2))
        self.assertEqual(
            [(f["code"], f["at"]) for f in flags], [("abrupt", 1), ("repeat", 2), ("freeze", 2.5)]
        )

    def test_subtitle(self):
        flags = subtitle_issues("1\n00:00:01,000 --> 00:00:01,500\n" + "x" * 41)
        self.assertEqual({f["code"] for f in flags}, {"fast", "brief", "overflow"})

    def test_relative_match(self):
        items = [("a", 1, "train"), ("b", 4, "boat")]
        flags = list(compare_queries(items, [[0.1, 0.2], [0.3, 0.21]]))
        self.assertEqual([(f["slot"], f["alternative"]) for f in flags], [("a", "b")])
        with self.assertRaises(ValueError):
            list(compare_queries(items, [[0.1]]))

    def test_strict_win(self):
        old = dict(
            technical_score=96, semantic_check="scored", frames_checked=3, issues=[issue("abrupt", 2, "a")]
        )
        new = dict(old, issues=[])
        self.assertTrue(better(old, new))
        for change in [
            dict(technical_score=95),
            dict(frames_checked=2),
            dict(semantic_check="failed"),
            dict(issues=[issue("freeze", 3, "b")]),
            dict(issues=old["issues"]),
        ]:
            self.assertFalse(better(old, new | change))

    @patch("workflows.critic.choose_local")
    @patch("workflows.critic.media_slots")
    def test_manual_and_advisory_untouched(self, slots, choose):
        asset = dict(origin="library", selection="metadata")
        for pinned, selected, code in [
            (True, asset, "freeze"),
            (False, dict(origin="library"), "repeat"),
            (False, asset, "mismatch"),
        ]:
            slots.return_value = [dict(key="1", pinned=pinned, asset=selected)]
            self.assertIsNone(propose(None, {}, [issue(code, 1, "1")]))
        choose.assert_not_called()
