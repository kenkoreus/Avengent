import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agents.growth.publisher import publish, status
from agents.growth.seo import chapters
from core.exceptions import InvalidAction
from infrastructure.repositories import Store


class YouTube(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        folder = Path(tmp.name) / "draft"
        folder.mkdir()
        (folder / "youtube.json").write_text('{"title":"Sample"}')
        (folder / "video.mp4").write_bytes(b"demo")
        db = Store(Path(tmp.name) / "test.sqlite")
        db.setup()
        self.key = db.create(1, "Sample", "")
        self.args = db, 1, self.key, folder
        mock = patch("agents.growth.publisher.client")
        self.api = mock.start().return_value
        self.addCleanup(mock.stop)
        self.videos = self.api.videos.return_value
        self.videos.insert.return_value.execute.return_value = {"id": "vid"}
        self.videos.list.return_value.execute.return_value = {"items": [{"status": {"privacyStatus": "private"}}]}

    def test_confirm_and_duplicate(self):
        with self.assertRaises(InvalidAction):
            publish(*self.args, "upload", "PRIVATE-old", False)
        self.api.videos.assert_not_called()
        result = publish(*self.args, "upload", "PRIVATE-draft", False)
        self.assertEqual(result["state"], "private")
        self.assertEqual(self.videos.insert.call_args.kwargs["body"]["status"]["privacyStatus"], "private")
        with self.assertRaises(InvalidAction):
            publish(*self.args, "upload", "PRIVATE-draft", False)
        self.videos.insert.assert_called_once()
        with self.assertRaises(InvalidAction):
            publish(*self.args, "public", "PRIVATE-draft")
        self.videos.update.return_value.execute.return_value = {"status": {"privacyStatus": "public"}}
        self.assertEqual(publish(*self.args, "public", "PUBLIC-vid")["state"], "public")

    def test_ambiguous_failure(self):
        self.videos.insert.return_value.execute.side_effect = TimeoutError()
        for _ in range(2):
            with self.assertRaises(InvalidAction):
                publish(*self.args, "upload", "PRIVATE-draft", False)
        self.videos.insert.assert_called_once()
        self.assertEqual(status(self.args[0], self.key)["state"], "upload_pending")

    def test_schedule(self):
        publish(*self.args, "upload", "PRIVATE-draft", False)
        with self.assertRaises(InvalidAction):
            publish(*self.args, "schedule", "SCHEDULE-vid", when="2000-01-01T00:00:00Z")
        stamp = "2099-01-01T00:00:00+00:00"
        self.videos.update.return_value.execute.return_value = {"status": {"publishAt": stamp}}
        row = publish(*self.args, "schedule", "SCHEDULE-vid", when="2099-01-01T07:00:00+07:00")
        self.assertEqual(row["publish_at"], stamp)
        self.assertEqual(row["state"], "scheduled")

    def test_chapters(self):
        rows = [dict(start=i, end=i+10) for i in (0, 10, 20)]
        self.assertEqual(len(chapters(rows, ["a", "b", "c"])), 3)
        self.assertFalse(chapters(rows[:2], ["a", "b"]))
