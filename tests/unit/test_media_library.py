import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from services.media import library, vision


def slot(i, kind="photo", query="river bridge"):
    return dict(key=str(i), asset=None, shot=dict(start=0, end=4, asset=dict(strategy=kind, query=query)))


class MediaLibraryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.folder = root / "visuals/v1/voice-1"
        self.folder.mkdir(parents=True)
        self.assets = root / "visuals/assets"
        self.assets.mkdir()
        self.photo = dict(
            title="River bridge sunset",
            file="bridge.jpg",
            license="owned",
            creator="Author",
            source="camera",
            approved=True,
        )
        Image.new("RGB", (1920, 1080), "blue").save(self.assets / "bridge.jpg")
        self.write([self.photo])

    def write(self, entries):
        (self.assets / "library.json").write_text(json.dumps(entries))

    def test_approval_paths_and_license(self):
        self.write(
            [
                self.photo | dict(approved=False),
                self.photo | dict(file="../bridge.jpg"),
                self.photo | dict(license="unknown"),
                self.photo | dict(creator=""),
                self.photo | dict(license="NASA-media"),
            ]
        )
        self.assertFalse(library.catalog(self.folder))

    @patch("services.media.vision.inspect_source", return_value=dict(state="ok", edge_score=4))
    def test_scene_selection_and_recovery(self, inspect):
        slots = [slot(1, "graphic"), slot(2) | dict(pinned=True), slot(3), slot(4)]
        self.assertEqual(library.choose_local(self.folder, slots, slots), 1)
        chosen = slots[2]["asset"]
        self.assertEqual(chosen["origin"], "library")
        self.assertEqual(chosen["width"], 1920)
        self.assertTrue((self.folder / chosen["file"]).is_file())
        self.assertFalse(slots[0]["asset"])
        self.assertFalse(slots[1]["asset"])
        self.assertEqual(library.choose_local(self.folder, slots, slots), 0)

    def test_reject_blur_and_unrelated(self):
        for state in ("soft", "unavailable", "abrupt"):
            slots = [slot(1), slot(2, query="apple trees")]
            with patch.object(vision, "inspect_source", return_value=dict(state=state)) as inspect:
                self.assertEqual(library.choose_local(self.folder, slots, slots), 0)
                inspect.assert_called_once()

    def test_short_or_static_clip_falls_back(self):
        (self.assets / "bridge.webm").write_bytes(b"webm")
        self.write([self.photo, self.photo | dict(file="bridge.webm")])
        slots = [slot(1, "video")]

        def info(item):
            name = item["path"].name
            return dict(
                file=name,
                width=1920,
                height=1080,
                kind=item["kind"],
                seconds=1 if name.endswith("webm") else 4,
            ), b"stub"

        with (
            patch.object(library, "inspect", side_effect=info),
            patch.object(vision, "inspect_source", return_value=dict(state="ok", edge_score=2)),
        ):
            self.assertEqual(library.choose_local(self.folder, slots, slots), 1)
        self.assertEqual(slots[0]["asset"]["kind"], "image")

    def test_cut_and_freeze_detection(self):
        with (
            patch.object(vision, "sample", return_value=bytes(vision.FRAME * 3)),
            patch.object(vision, "peak_change", return_value=55),
        ):
            detail = vision.inspect_source(b"", True, 5)
        self.assertEqual(detail["state"], "abrupt")
        self.assertFalse(detail["motion"])

    def test_spread_priorities(self):
        slots = [slot(i, "video") for i in range(7)]
        self.assertEqual([s["key"] for s in library.spread(slots)[:3]], ["0", "3", "6"])

    def test_window_bounds(self):
        self.assertEqual(library.windows(3, 5), ())
        self.assertEqual(library.windows(5.1, 5), (0.0,))
        self.assertEqual(library.windows(6, 5), (0.0, 1.0))
        self.assertEqual(library.windows(12, 4), (0.0, 4.0, 8.0))
        with self.assertRaises(ValueError):
            vision.window_filter(-1, 5)

    def test_exclude_bad_intro_and_end(self):
        video = dict(kind="video", seconds=12)
        with patch.object(
            vision,
            "inspect_source",
            side_effect=[
                dict(state="abrupt", motion=True),
                dict(state="ok", motion=True),
                dict(state="ok", motion=False),
            ],
        ):
            pool = list(library.excerpts(video, b"test", 4))
        self.assertEqual(len(pool), 1)
        self.assertEqual(pool[0][0]["source_start"], 4)
        self.assertEqual(pool[0][0]["windows_checked"], 3)

    def test_clip_reads_selected_offsets(self):
        clips = [(dict(kind="video", source_start=n), b"same") for n in (0, 3, 6)]
        with (
            patch.object(vision, "available", return_value=True),
            patch.object(vision, "sample", return_value=bytes(vision.FRAME)) as sample,
            patch.object(vision, "scores", return_value=[[0.1, 0.15, 0.28]]),
        ):
            (item, _), status = vision.choose(clips, "forest path", 4)
        self.assertEqual(status, "scored")
        self.assertEqual([c.args[-1] for c in sample.call_args_list], [0, 3, 6])
        self.assertEqual(item["source_start"], 6)
