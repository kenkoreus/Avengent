import json
import tempfile
import unittest
from pathlib import Path

from tools.demo_dashboard import generate


class DashboardTests(unittest.TestCase):
    def test_viewer_and_admin_return(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertEqual(generate(root), 0)
            folder = root / "reports/sprint9"
            page = (folder / "index.html").read_text("utf8")
            for title in ("Đang làm gì?", "Đã làm gì?", "Sắp làm gì?"):
                self.assertIn(title, page)
            for private in ("<video", "admin.html", "review.html", "video.mp4"):
                self.assertNotIn(private, page)
            self.assertTrue((folder / "avengent.png").is_file())
            (folder / "admin.html").write_text('<a href="../demo/one/review.html">Review</a>')
            clip = folder.parent / "demo/one"
            clip.mkdir(parents=True)
            (clip / "video.mp4").touch()
            (clip / "quality.json").write_text('{"score":95}')
            (clip / "storyboard.json").write_text(json.dumps(dict(scenes=[dict(start=0, end=1)])))
            self.assertEqual(generate(root), 1)
            self.assertIn('href="../../sprint9/admin.html"', (clip / "review.html").read_text("utf8"))

    def test_admin_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = root / "reports/sprint9"
            clip = folder / "example"
            clip.mkdir(parents=True)
            (clip / "video.mp4").touch()
            (clip / "quality.json").write_text('{"score":96}')
            (clip / "critic.json").write_text('{"issues":[{"code":"freeze"}]}')
            (clip / "storyboard.json").write_text(json.dumps(dict(scenes=[dict(start=0, end=62)])))
            item = dict(link="example/review.html", group="long", title="<test>")
            (folder / "reviews.json").write_text(json.dumps([item]))
            self.assertEqual(generate(root), 1)
            self.assertTrue((folder / "midnight.css").is_file())
            page = (folder / "admin.html").read_text("utf8")
            for expected in ('href="index.html"', 'data-flags="1"', "01:02", "&lt;test&gt;"):
                self.assertIn(expected, page)
            item["link"] = "../../private/review.html"
            (folder / "reviews.json").write_text(json.dumps([item]))
            with self.assertRaises(ValueError):
                generate(root)
