import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from core.artifacts import manifest
from core.checkpoints import checkpoint_path
from core.runtime import font_file, interpreter, lock_process
from services.tts.audio import spoken
from tools.snapshot import transfer


class PlatformTests(unittest.TestCase):
    def test_result_scope(self):
        params = dict(task_id="42", run_key="R", kind="report", version="1")
        first = manifest(agent_id="reports", **params)
        self.assertEqual(first, manifest(agent_id="reports", **params))
        second = manifest(agent_id="reports", **dict(params, run_key="S", version="2"))
        other = manifest(agent_id="news", **params)
        self.assertEqual(first["artifact_id"], second["artifact_id"])
        self.assertNotEqual(first["run_id"], second["run_id"])
        for key in ("artifact_id", "run_id"):
            self.assertNotEqual(first[key], other[key])
        self.assertEqual(first["visibility"], "private")

    def test_runtime(self):
        root = Path("example")
        self.assertEqual(interpreter(root, ".venv", platform="posix"), root / ".venv/bin/python")
        self.assertEqual(interpreter(root, ".venv", platform="nt"), root / ".venv/Scripts/python.exe")
        with patch("core.runtime.os", name="posix") as system:
            system.name = "posix"
            self.assertEqual(font_file(ui=True, bold=True), "DejaVuSans-Bold.ttf")
        self.assertIn("phần trăm", spoken("Báo cáo tăng 15%"))

    def test_single_host_lock(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "test.lock"
            with path.open("a+b") as first, path.open("a+b") as second:
                lock_process(first)
                with self.assertRaises(OSError):
                    lock_process(second)
            with path.open("a+b") as reopened:
                lock_process(reopened)

    def test_backup_restore(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            db = root / "old.sqlite3"
            projects = root / "projects"
            projects.mkdir()
            (projects / "sample.txt").write_text("private")
            (root / ".env").write_text("excluded")
            for path in (db, checkpoint_path(SimpleNamespace(path=db))):
                with closing(sqlite3.connect(path)) as c, c:
                    c.execute("CREATE TABLE records AS SELECT 1 AS id")
            snapshot = root / "backup"
            transfer(snapshot, database=db, projects=projects)
            dest = root / "restore"
            transfer(dest, snapshot=snapshot)
            self.assertFalse((dest / ".env").exists())
            self.assertEqual((dest / "projects/sample.txt").read_text(), "private")
            restored = dest / "avengent.sqlite3"
            for path in (restored, checkpoint_path(SimpleNamespace(path=restored))):
                with closing(sqlite3.connect(path)) as c:
                    self.assertEqual(c.execute("SELECT id FROM records").fetchone(), (1,))
            with self.assertRaises(FileExistsError):
                transfer(dest, snapshot=snapshot)
            (snapshot / "projects/sample.txt").write_text("damaged")
            with self.assertRaises(ValueError):
                transfer(root / "bad", snapshot=snapshot)
