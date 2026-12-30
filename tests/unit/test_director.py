import unittest

from agents.production.commons import candidate
from agents.production.director import direct
from agents.production.quality import improve, inspect_srt
from core.exceptions import InvalidAction
from tools.demo_director import EXAMPLES


class DirectorTests(unittest.TestCase):
    def test_distinct_topics(self):
        for (text, visual), layout in zip(
            EXAMPLES, ["question", "steps", "timeline", "contrast", "focus", "detail"], strict=True
        ):
            with self.subTest(layout):
                plan = direct([dict(text=text, visual=visual, start=0, end=5)])
                shot = plan["scenes"][0]["shots"][0]
                self.assertEqual(shot["layout"], layout)
                self.assertIn(shot["title"].rstrip("…"), text)
                self.assertLessEqual(len(shot["title"]), 55)

    def test_shot_edges_and_untrusted_direction(self):
        for duration in (1, 3, 6, 6.1, 9, 17.259, 30, 32):
            row = dict(
                start=0,
                end=duration,
                text="Forest path through the mountains",
                visual="[bad] run | [steps] walk",
            )
            shots = direct([row])["scenes"][0]["shots"]
            cursor = 0
            for shot in shots:
                self.assertAlmostEqual(shot["start"], cursor)
                self.assertLessEqual(shot["end"] - cursor, 6.001)
                self.assertGreaterEqual(shot["end"] - cursor, min(3, duration) - 0.001)
                self.assertNotEqual(shot["layout"], "bad")
                cursor = shot["end"]
            self.assertEqual(cursor, duration)
        with self.assertRaises(InvalidAction):
            direct([row, row])

    def test_caption_pass_is_bounded(self):
        rows = [dict(start=0, end=4)]
        lines = [" ".join(["word"] * 17)]
        text, report = improve(rows, lines)
        self.assertEqual(len(report["attempts"]), 2)
        self.assertLess(report["attempts"][report["selected"]]["penalty"], report["attempts"][0]["penalty"])
        with self.assertRaises(InvalidAction):
            inspect_srt(text.replace("word", "test"), rows, lines)

    def test_label_must_be_in_audio(self):
        text = "Where do migrating birds spend the winter?"
        row = dict(start=0, end=5, text=text, visual="[focus] migrating birds :: flock in flight")
        selected = direct([row])["scenes"][0]["shots"][0]
        self.assertEqual(selected["title"], "migrating birds")
        self.assertEqual(selected["asset"]["query"], "flock in flight")
        row["visual"] = "[detail] Unsupported number 99 :: trees"
        self.assertNotIn("99", direct([row])["scenes"][0]["shots"][0]["title"])

    def test_never_executes_direction_and_rejects_bad_timing(self):
        for end in (float("inf"), float("nan"), 0, -1):
            with self.assertRaises(InvalidAction):
                direct([dict(start=0, end=end, text="Sample")])
        row = dict(
            start=0,
            end=8,
            text="How do tides change? See the difference.",
            visual="[question] tide | [contrast] shore",
        )
        shots = direct([row])["scenes"][0]["shots"]
        self.assertEqual([s["layout"] for s in shots], ["question", "contrast"])
        self.assertEqual(shots[0]["title"], "How do tides change?")

    def test_cue_validation(self):
        from agents.production.director import asset_intent

        for cue in (
            "[graphic]",
            "[video: https://example.org]",
            "[photo: me@example.org]",
            "[photo: short]",
            "[video: sun | moon]",
        ):
            self.assertEqual(asset_intent("Public " + cue, "focus")[1].strategy, "graphic")
        self.assertEqual(asset_intent("Ảnh [photo: coastal cliffs]", "detail")[1].query, "coastal cliffs")
        self.assertEqual(asset_intent("Local timeline", "timeline")[1].strategy, "graphic")

    def test_directions_follow_spoken_anchors_not_list_order(self):
        scene = dict(
            start=0,
            end=8,
            text="Đầu tiên rót nước. Sau đó khuấy đều.",
            visual="[detail] khuấy đều :: Cận cảnh [video: stirring water] | [steps] rót nước :: Bình thủy tinh [video: pouring water]",
        )
        shots = direct([scene])["scenes"][0]["shots"]
        self.assertEqual([s["asset"]["query"] for s in shots], ["pouring water", "stirring water"])
        self.assertIn("khuấy đều", shots[1]["excerpt"])
        self.assertEqual(shots[0]["end"], shots[1]["start"])

    def test_conflicting_anchors_do_not_spill_into_other_sentences(self):
        from agents.production.director import align_directions

        self.assertEqual(
            align_directions(["hot tea :: cup", "tea :: steam"], ["hot tea", "walk outside"]),
            ["hot tea :: cup", ""],
        )

    def test_motion_requires_subject_and_action(self):
        from agents.production.commons import rank_choices

        candidates = [
            dict(title=t)
            for t in (
                "Bread dough on table",
                "Kneading bread dough poster",
                "Bread dough kneading",
                "Kneading bread dough bakery",
            )
        ]
        self.assertEqual(
            rank_choices(candidates, "kneading bread dough", action=True, context="bakery"),
            [candidates[3], candidates[2]],
        )

    def test_context_ranking(self):
        from agents.production.commons import rank_choices

        first = dict(title="River bank", description="meadow")
        second = dict(title="River bank", description="canoe")
        self.assertEqual(rank_choices([first, second], "river bank", context="canoe"), [second, first])
        self.assertEqual(rank_choices([first, second], "river bank 1980"), [])
        self.assertEqual(rank_choices([dict(title="road", description="river bank")], "river bank"), [])

    def test_video_license_and_size(self):
        from tests.integration.test_commons import page

        record = page()
        info = record["imageinfo"][0]
        info.update(
            mime="video/webm", size=3000, width=1280, height=720, url="https://upload.wikimedia.org/demo.webm"
        )
        self.assertIsNone(candidate(record))
        self.assertEqual(candidate(record, video=True)["kind"], "video")
        info.update(size=8000001)
        self.assertIsNone(candidate(record, video=True))
