import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agents.production.critic import better, issue
from agents.production.review import review
from agents.production.shot_review import captions, cue_queries, read_cues, score_cues
from agents.production.storyboard import save
from core.exceptions import InvalidAction
from infrastructure.assisted import get_run
from infrastructure.repositories import Store
from tools.review_votes import compare


class Sprint9(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.board = {"scenes": [dict(scene=1, start=0, end=2, text="Cà phê!")]}

    def test_captions(self):
        path = self.folder / "voice.srt"
        self.assertEqual(captions(self.folder, self.board, issue)[1]["status"], "missing")
        path.write_text("1\n00:00:00,000 --> 00:00:02,000\nCÀ PHÊ", "utf8")
        self.assertEqual(captions(self.folder, self.board, issue)[2], [])
        path.write_text("1\n00:00:00,400 --> 00:00:02,000\nTea", "utf8")
        self.assertEqual(
            [f["code"] for f in captions(self.folder, self.board, issue)[2]],
            ["caption_timing", "caption_text"],
        )
        path.write_text("bad")
        self.assertEqual(captions(self.folder, self.board, issue)[1]["status"], "invalid")

    def test_cue_boundaries(self):
        cues = read_cues("1\n00:00:00,000 --> 00:00:01,000\na\n\n2\n00:00:01,000 --> 00:00:02,000\nb")
        self.assertEqual(cue_queries(cues, self.board["scenes"]), (["a", "b"], [0, 1, 1]))
        with self.assertRaises(ValueError):
            read_cues("1\n00:00:00,000 --> 00:00:02,000\na\n\n2\n00:00:01,000 --> 00:00:03,000\nb")

    def test_distinct_shots(self):
        report = dict(observations={"a": {}, "b": {}})
        args = ([("a", 1, "x"), ("b", 3, "y")], report, issue)
        scores = [[0.1] * 3 + [0.45] * 3, [0.1] * 3 + [0.5] * 3]
        flags = score_cues(scores, [0] * 3 + [1] * 3, *args)
        self.assertEqual([(f["slot"], f["alternative"]) for f in flags], [("a", "b")])
        self.assertEqual(score_cues(scores, [0] * 6, *args), [])
        scores[0][0] = float("nan")
        with self.assertRaises(ValueError):
            score_cues(scores, [0] * 6, *args)

    def test_no_coverage_loss(self):
        old = dict(
            technical_score=90,
            semantic_check="scored",
            frames_checked=3,
            caption_frames=3,
            observations={"1": dict(similarity=0.4, caption_similarity=0.4, caption_frames=3)},
            issues=[issue("repeat", 0, "1")],
        )
        new = dict(old, issues=[])
        self.assertTrue(better(old, new))
        self.assertFalse(better(old, dict(new, caption_frames=2)))
        self.assertFalse(better(old, dict(new, observations={})))
        self.assertFalse(
            better(old, dict(new, observations={"1": dict(old["observations"]["1"], caption_similarity=0.1)}))
        )

    def test_votes(self):
        save(self.folder / "storyboard.json", self.board)
        save(self.folder / "critic.json", dict(revision=self.folder.name, issues=[]))
        vote = dict(revision=self.folder.name, votes=[], scenes=[dict(scene=1, at=0, vote="missed")])
        self.assertEqual(compare(self.folder, vote)["scenes"], {"missed": 1})
        with self.assertRaises(ValueError):
            compare(self.folder, dict(vote, revision="other"))

    def setup_trial(self):
        store = Store(self.folder / "state.sqlite3")
        store.setup()
        key = store.create(1, "Sample", "", channel=1, assisted=True)
        source = self.folder / key / "visuals/v1/voice-1"
        base = self.folder / key / "renders/v1/voice-1"
        orig = base / "111111111111"
        trial = base / "222222222222"
        for folder in (orig, trial):
            folder.mkdir(parents=True)
            (folder / "video.mp4").write_bytes(b"sample")
            save(folder / "storyboard.json", self.board)
            save(folder / "repair.json", dict(original=orig.name, trial=trial.name, result="selected"))
        save(trial / "input-board.json", self.board)
        digest = hashlib.sha256((trial / "storyboard.json").read_bytes()).hexdigest()
        save(base / "current.json", dict(id=trial.name, status="pending", critic_revision=digest))
        with store.connection(True) as db:
            db.execute("UPDATE assisted_runs SET stage='REVIEW',revision=?", (trial.name,))
        mock = patch("agents.production.review.storyboard", return_value=(source, self.board))
        mock.start()
        self.addCleanup(mock.stop)
        return (store, self.folder, 1, key), orig, trial

    def test_restore_pending(self):
        args, orig, trial = self.setup_trial()
        self.assertEqual(review(args, "restore", trial.name, None), (orig, "pending"))
        self.assertTrue((trial / "video.mp4").exists())
        row = get_run(args[0], args[3])
        self.assertEqual((row["stage"], row["revision"]), ("PACKAGE", orig.name))
        with self.assertRaises(InvalidAction):
            review(args, "restore", trial.name, None)

    def test_restore_rejects_stale_or_changed(self):
        args, orig, trial = self.setup_trial()
        with self.assertRaises(InvalidAction):
            review(args, "restore", orig.name, None)
        save(orig / "storyboard.json", {})
        with self.assertRaises(InvalidAction):
            review(args, "restore", trial.name, None)
        self.assertEqual(review(args, "preview", None, None), (trial, "pending"))
