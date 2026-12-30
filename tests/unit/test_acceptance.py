import json
import tempfile
import unittest
from pathlib import Path

from agents.production.subtitle import subtitles
from tools.acceptance_video import audit_cues


class AcceptanceTests(unittest.TestCase):
    def test_cue_timing_and_text(self):
        rows = [
            dict(start=0, end=1.25, text="Đây là ví dụ."),
            dict(start=1.25, end=2.5, text="Kiểm tra lời thoại."),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "storyboard.json").write_text(json.dumps(dict(scenes=rows)))
            srt = folder / "voice.srt"
            body = subtitles(rows, [r["text"] for r in rows])
            srt.write_text(body, encoding="utf8")
            self.assertEqual(audit_cues(folder)["duration_ms"], 2500)
            for bad in [
                body.replace("250", "240", 1),
                body.replace("ví dụ", "nội dung"),
                body.replace("250", "200"),
            ]:
                srt.write_text(bad, encoding="utf8")
                with self.assertRaises(ValueError):
                    audit_cues(folder)
