import unittest

from agents.production.quality import improve
from agents.production.subtitle import subtitles
from core.exceptions import InvalidAction
from services.media.captions import Segment, caption_transcript


class SharedCaptions(unittest.TestCase):
    def test_audio_lesson_without_video(self):
        transcript = [Segment(0, 2.5, "Bài học đầu tiên"), Segment(2.5, 5, "Hai < ba")]
        body, report = caption_transcript(iter(transcript))
        self.assertEqual(
            body,
            "1\n00:00:00,000 --> 00:00:02,500\nBài học đầu tiên\n\n2\n00:00:02,500 --> 00:00:05,000\nHai ‹ ba\n",
        )
        self.assertEqual(report["attempts"][0]["penalty"], 0)

    def test_video_compatibility(self):
        rows = [{"start": 0, "end": 2}]
        lines = ["Đây là một câu dài để thử lựa chọn cách ngắt dòng khi thời gian đọc bị giới hạn."]
        body, report = caption_transcript([Segment(0, 2, lines[0])])
        self.assertEqual((body, report), improve(rows, lines))
        self.assertEqual(len(report["attempts"]), 2)
        self.assertEqual(body, subtitles(rows, lines, balanced=bool(report["selected"])))

    def test_invalid_transcripts(self):
        for transcript in (
            [],
            [Segment(0, 1, " ")],
            [Segment(0, float("nan"), "a")],
            [Segment(0, 0.0001, "b")],
            [Segment(0, 2, "a"), Segment(1, 3, "b")],
        ):
            with self.subTest(transcript=transcript), self.assertRaises(InvalidAction):
                caption_transcript(transcript)
