import unittest
from unittest.mock import patch

from agents.production.critic import better, inspect_slots, issue
from agents.production.perception import graphic_content
from agents.production.storyboard import media_slots
from services.media import vision
from services.media.metrics import cadence_events
from tools.audit_render import from_edl


class CadenceTests(unittest.TestCase):
    def test_clustered_holds(self):
        samples = [1.0] * 90
        for pos in (10, 22, 36):
            samples[pos : pos + 3] = [0.01] * 3
        flags = list(inspect_slots([dict(key="2", shot=dict(start=0, end=3))], samples, 30))
        self.assertEqual(
            [(f["code"], f["slot"], f["at"], f["until"], f["events"]) for f in flags],
            [("stutter", "2", 0.333, 1.3, 3)],
        )

    def test_pulses(self):
        values = [0.75] * 90
        for pos in (15, 26, 38):
            values[pos] = 6
        self.assertEqual([f["code"] for f in cadence_events(values, 30, 0, 3)], ["motion_pulse"])
        values[26] = 40
        self.assertFalse(list(cadence_events(values, 30, 0, 3)))

    def test_shot_edges_slow_pan_and_static(self):
        for values in (
            [0] * 90,
            [0.01] * 90,
            [0.05 * i for i in range(90)],
            [1, 0] * 45,
            [0, 0, 1] * 2 + [1] * 78 + [0, 0, 1] * 2,
        ):
            self.assertFalse(list(cadence_events(values, 30, 0, 3)))
        values = [1] * 90
        for pos in (14, 43, 60):
            values[pos : pos + 3] = [0] * 3
        self.assertFalse(list(cadence_events(values, 30, 0, 3)))

    def test_legacy_edl(self):
        board = dict(scenes=[dict(start=0, end=3, text="demo")])
        edits = [
            dict(start=0, end=1, kind="v2:8"),
            dict(start=1, end=2, kind="p3"),
            dict(start=2, end=3, kind="diagram"),
        ]
        slots = list(media_slots(from_edl(board, edits, 30)))
        self.assertEqual([s["asset"] and s["asset"]["kind"] for s in slots], ["video", "image", None])
        self.assertNotIn("shots", board["scenes"][0])
        for invalid in ([], edits[1:], edits[:-1], [dict(start=0, end=float("nan"), kind="x")]):
            with self.assertRaises(ValueError):
                from_edl(board, invalid, 30)

    def test_graphics_with_captions(self):
        samples = [
            (dict(key=str(i), narration=text, shot=dict(start=i, end=i + 1)), [b"frame"] * 3)
            for i, text in enumerate(("Hơi nước", "Hạt cà phê"))
        ]
        cues = [(0, 1000, "Hơi nước"), (1000, 2000, "Hạt cà phê")]
        matrix = [[0.1] * 3 + [0.4] * 3, [0.4] * 3 + [0.1] * 3]
        report = {}
        with (
            patch.object(vision, "multilingual", return_value=True),
            patch.object(vision, "scores", return_value=matrix * 2) as score,
        ):
            flags = graphic_content(samples, cues, report, issue)
            self.assertEqual({f["code"] for f in flags}, {"graphic_context", "caption_visual"})
            self.assertEqual(report["caption_frames"], 6)
            self.assertEqual(report["frames_checked"], 6)
            self.assertNotIn("aesthetic", score.call_args.args[0])
            score.return_value = [[1]]
            self.assertEqual(graphic_content(samples, cues, {}, issue), [])
            self.assertFalse(vision.LOCK.locked())

    def test_graphic_semantics_unavailable(self):
        report = {}
        with patch.object(vision, "multilingual", return_value=False):
            self.assertEqual(graphic_content([], [], report, issue), [])
        self.assertEqual(report["semantic_check"], "unavailable")
        old = dict(
            technical_score=90,
            frames_checked=0,
            semantic_check="insufficient_queries",
            graphics=dict(frames_checked=6),
            issues=[issue("graphic_repeat", 0, "1")],
        )
        self.assertFalse(better(old, dict(old, graphics=report, issues=[])))
