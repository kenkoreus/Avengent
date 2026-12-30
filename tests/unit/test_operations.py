import os
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from tools import operations as ops


class Operations(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        (self.root / "data").mkdir()
        root = patch.object(ops, "ROOT", self.root)
        root.start()
        self.addCleanup(root.stop)
        output = patch("builtins.print")
        output.start()
        self.addCleanup(output.stop)

    def test_setup_creates_config_once(self):
        args = SimpleNamespace(skip_models=True, skip_ffmpeg=True)
        (self.root / ".env.example").write_bytes(b"AI_ENABLED=false")
        ops.assets(args)
        env = self.root / ".env"
        self.assertEqual(env.read_bytes(), b"AI_ENABLED=false")
        env.write_bytes(b"custom")
        ops.assets(args)
        self.assertEqual(env.read_bytes(), b"custom")

    def test_database_check_readonly(self):
        path = self.root / "test.sqlite3"
        ops.database_check(path)
        self.assertFalse(path.exists())
        with closing(sqlite3.connect(path)) as db:
            db.execute("CREATE TABLE demo(n INTEGER)")
        original = path.read_bytes()
        ops.database_check(path)
        self.assertEqual(path.read_bytes(), original)
        path.write_bytes(b"not a database")
        with self.assertRaises(sqlite3.DatabaseError):
            ops.database_check(path)

    @patch("main.main")
    def test_offline_start(self, launch):
        with patch.object(ops, "configuration", return_value=(None, None, self.root / "test.db")):
            self.assertEqual(ops.start(SimpleNamespace(check_only=True)), 0)
        launch.assert_not_called()

    @unittest.skipUnless(os.name == "nt", "Windows file locking")
    def test_start_lock_and_release(self):
        args = SimpleNamespace(check_only=False)

        def nested():
            with self.assertRaises(SystemExit):
                ops.start(args)

        with patch("main.main", side_effect=nested) as launch:
            ops.start(args)
            ops.start(args)
            self.assertEqual(launch.call_count, 2)

    def test_offline_doctor(self):
        args = SimpleNamespace(online=False, strict=False, tests=False)
        bot = SimpleNamespace(store=SimpleNamespace(engine="langgraph"), settings=True)
        with (
            patch.object(ops, "configuration", return_value=(bot, "dummy", self.root / "test.db")),
            patch.object(ops, "run"),
            patch.object(ops, "ffmpeg_check"),
            patch.object(ops, "voice_check", return_value=False),
            patch.object(ops, "discord_check") as online,
        ):
            self.assertEqual(ops.doctor(args), 0)
            args.strict = True
            self.assertEqual(ops.doctor(args), 1)
            online.assert_not_called()
