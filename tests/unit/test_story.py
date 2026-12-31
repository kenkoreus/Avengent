import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from agents.content.story import idea_pairs, outline, style_checks, timing_notes
from integrations.discord.voice_worker import package


class Story(unittest.TestCase):
    def test_selection(self):
        for topic, label in [
            ("Hướng dẫn trồng rau", "Hướng dẫn"),
            ("X vs Y", "So sánh"),
            ("Lịch sử máy ảnh", "Kể chuyện"),
            ("Ánh sáng", "Giải thích"),
        ]:
            self.assertEqual(outline(dict(topic=topic))["format"], label)
        self.assertEqual(outline(dict(topic="X vs Y", instructions="[story:guide]"))["format"], "Hướng dẫn")

    def test_repeat(self):
        line = "Một người đi bộ qua cầu rồi dừng lại để quan sát dòng sông."
        result = list(style_checks([dict(narration=line), dict(narration="Như chúng ta đều biết. " + line)]))
        self.assertEqual([n for n, _ in result], [2, 2])

    def test_timing(self):
        script = json.dumps(dict(scenes=[dict(seconds=20), dict(seconds=20)]))
        timeline = dict(
            script_version=2,
            scenes=[
                dict(index=0, start=0, end=8),
                dict(index=1, start=8, end=34),
                dict(index=2, start=34, end=46),
            ],
        )
        notes = timing_notes(script, timeline)
        self.assertIn("Cảnh 2", notes[0])
        self.assertIn("rút gọn", notes[1])
        self.assertFalse(timing_notes("legacy", timeline))
        with TemporaryDirectory() as root:
            folder = Path(root) / "T/audio/v1"
            folder.mkdir(parents=True)
            (folder / "timeline.json").write_text(json.dumps(timeline), "utf8")
            (folder / "narration.wav").touch()
            for version in (1, 2):
                summary, files = package(
                    root, dict(task_id="T", version=1, seconds=46, script_version=version, script=script)
                )
                for file in files:
                    file.close()
                self.assertEqual("Cảnh 2" in summary, version == 2)

    def test_reordered_idea_and_caveats(self):
        first = "Bạn có thể sử dụng bộ lọc để tìm nhanh tài liệu trong thư mục."
        other = "Để tìm nhanh tài liệu trong thư mục, bạn dùng bộ lọc."

        def detect(text):
            return list(idea_pairs([dict(scene=1, text=first), dict(scene=2, text=text)]))

        self.assertEqual(detect(other), [dict(first=1, second=2, scenes=[1, 2])])
        for text in [
            first,
            "Tóm lại, " + other,
            other.replace("dùng", "không dùng"),
            other.replace("lọc", "lọc 2"),
            "Bộ lọc giúp thu hẹp phạm vi theo ngày tạo và loại tài liệu.",
        ]:
            self.assertFalse(detect(text))

    def test_refiner_scope(self):
        from agents.content.refiner import revision_job

        for code in ("hook", "pacing"):
            report = dict(
                score=60, units=100, issues=[], deductions={code: 5}, idea_pairs=[dict(scenes=[1, 3])]
            )
            job = dict(script=json.dumps(dict(quality=report)), options=dict(minutes=1), round=1)
            feedback = revision_job(job)["feedback"]
            self.assertEqual("possible_repeats" in feedback, code == "pacing")

    def test_semantic_repeats(self):
        from agents.content.idea_review import review_ideas
        from agents.content.refiner import revision_job
        from tools.benchmark_story import CASES

        claims = [dict(scene=i + 1, text=text) for i, text in enumerate(CASES[3][:2])]
        q = dict(claims=claims, issues=[], deductions={"pacing": 5}, units=100, score=65)
        review_ideas(q, lambda req, frames: [[1, 0.85], [0.85, 1]])
        self.assertEqual(q["idea_pairs"], [dict(first=1, second=2, scenes=[1, 2], method="semantic")])
        job = dict(script=json.dumps(dict(quality=q)), options=dict(minutes=1), round=1)
        self.assertNotIn("possible_repeats", revision_job(job)["feedback"])
        review_ideas(q, lambda req, frames: [[1, float("nan")], [0.85, 1]])
        self.assertEqual(q["idea_review"], "UNAVAILABLE")
        self.assertFalse(q["idea_pairs"])
        self.assertEqual(q["score"], 65)

    def test_semantic_exclusions(self):
        from agents.content.idea_review import review_ideas
        from tools.benchmark_story import CASES

        first, other, _ = CASES[3]
        for second in ["Không " + other, "Tóm lại, " + other, "15 " + other, other + "?"]:
            q = dict(claims=[dict(scene=1, text=first), dict(scene=2, text=second)])
            review_ideas(q, lambda *args: self.fail("ineligible pair"))
            self.assertFalse(q["idea_pairs"])

    def test_margin_for_weak_pairs(self):
        from agents.content.idea_review import review_ideas
        from tools.benchmark_story import CASES

        texts = [CASES[3][0], CASES[3][1], CASES[0][0]]
        q = dict(claims=[dict(text=t, scene=n) for n, t in enumerate(texts, 1)])
        for competitor, expected in ((0.48, 1), (0.58, 0)):
            review_ideas(q, lambda *_: [[1, 0.61, competitor], [0.61, 1, 0.1], [competitor, 0.1, 1]])
            self.assertEqual(len(q["idea_pairs"]), expected)
        q["claims"].pop()
        review_ideas(q, lambda *_: [[1, 0.61], [0.61, 1]])
        self.assertFalse(q["idea_pairs"])

    def test_direction_markers(self):
        from agents.content.idea_review import review_ideas

        first = "Giá điện tăng mạnh vào mùa hè."
        other = "Chi phí sử dụng năng lượng cao hơn trước."
        q = dict(claims=[dict(scene=1, text=first), dict(scene=2, text=other)])
        for value, expected in ((0.75, 0), (0.85, 1)):
            review_ideas(q, lambda *_: [[1, value], [value, 1]])
            self.assertEqual(len(q["idea_pairs"]), expected)
        q["claims"][1]["text"] = "Chi phí sử dụng năng lượng giảm mạnh."
        review_ideas(q, lambda *_: self.fail("opposite directions"))
        self.assertFalse(q["idea_pairs"])
