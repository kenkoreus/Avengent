import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agents.production.preview import preview, segments
from core.exceptions import InvalidAction
from tools.review_local import build


class ReviewLocal(unittest.TestCase):
    def test_short_and_long(self):
        self.assertEqual(segments(23), [(0, 23)])
        for duration in (40.01, 41, 80, 120, 246.233, 900):
            parts = segments(duration, "00:00:08,000 --> 00:00:10,000")
            self.assertEqual(len(parts), 4)
            self.assertEqual(parts[0], (0, 8))
            self.assertEqual(parts[-1][1], duration)
            self.assertTrue(all(a < b for a, b in parts))
            self.assertTrue(all(a[1] <= b[0] for a, b in zip(parts, parts[1:])))

    def test_local_page_escapes_script_text(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "video.mp4").write_bytes(b"demo")
            text = "</script><script>alert(1)</script>"
            (root / "storyboard.json").write_text(json.dumps(dict(scenes=[dict(start=0, end=5, text=text)])))
            (root / "quality.json").write_text('{"score":95}')
            page = build(root).read_text("utf8")
            self.assertNotIn(text, page)
            self.assertIn(r"\u003c/script>", page)
            self.assertEqual(preview(root, 10), root / "video.mp4")

    @patch("agents.production.preview.binary", return_value="ffprobe")
    @patch("agents.production.preview.run", return_value=b"80")
    def test_limit_and_cache(self, probe, binary):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "video.mp4").write_bytes(bytes(4000000))

            def write(folder, parts, rate, path):
                path.write_bytes(bytes(3500000 if encode.call_count == 1 else 900000))

            with patch("agents.production.preview.encode", side_effect=write) as encode:
                result = preview(root, 2500000)
                self.assertEqual(encode.call_count, 2)
                self.assertEqual(preview(root, 2500000), result)
                self.assertEqual(encode.call_count, 2)
                with self.assertRaises(InvalidAction):
                    preview(root, 100)
                self.assertEqual(result.stat().st_size, 900000)
