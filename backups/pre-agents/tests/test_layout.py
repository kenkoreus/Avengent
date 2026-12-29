import runpy
import unittest
from contextlib import chdir
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from avengent.config import ENV_FILE, config

PROJECT = Path(__file__).resolve().parents[1]


class LayoutTests(unittest.TestCase):
    def test_launchers_share_main(self):
        with patch("avengent.app.main") as start:
            runpy.run_path(str(PROJECT / "bot.py"), run_name="__main__")
            start.assert_called_once_with()
            start.reset_mock()
            runpy.run_module("avengent", run_name="__main__")
            start.assert_called_once_with()

    def test_database_paths_from_other_directory(self):
        env = dict(DISCORD_BOT_TOKEN="dummy", DISCORD_GUILD_ID="1", DISCORD_ADMIN_ID="2")
        with TemporaryDirectory() as folder, chdir(folder):
            self.assertEqual(ENV_FILE, PROJECT / ".env")
            self.assertEqual(config(env)[3], PROJECT / "avengent.sqlite3")
            for path in [Path("custom.db"), Path(folder) / "external.db"]:
                self.assertEqual(config(dict(env, DATABASE_PATH=str(path)))[3], PROJECT / path)
