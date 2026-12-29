import runpy
import unittest
from contextlib import chdir
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from core.checkpoints import checkpoint_path
from core.config import ENV_FILE, config
from infrastructure.projects import ASSET_DIRS, prepare_project

PROJECT = Path(__file__).resolve().parents[2]


class LayoutTests(unittest.TestCase):
    def test_launchers_share_main(self):
        with patch("main.main") as start:
            runpy.run_path(str(PROJECT / "bot.py"), run_name="__main__")
            start.assert_called_once_with()
            start.reset_mock()
            runpy.run_module("avengent", run_name="__main__")
            start.assert_called_once_with()

    def test_database_paths_from_other_directory(self):
        env = dict(DISCORD_BOT_TOKEN="dummy", DISCORD_GUILD_ID="1", DISCORD_ADMIN_ID="2")
        with TemporaryDirectory() as folder, chdir(folder):
            self.assertEqual(ENV_FILE, PROJECT / ".env")
            with patch("core.config.ROOT", Path(folder)):
                data = Path(folder) / "data"
                data.mkdir()
                self.assertEqual(config(env)[3], data / "avengent.sqlite3")
                legacy = Path(folder) / "avengent.sqlite3"
                legacy.touch()
                self.assertEqual(config(env)[3], legacy)
                self.assertEqual(
                    config(dict(env, DATABASE_PATH="data/avengent.sqlite3"))[3], data / legacy.name
                )
            for path in [Path("custom.db"), Path(folder) / "external.db"]:
                self.assertEqual(config(dict(env, DATABASE_PATH=str(path)))[3], PROJECT / path)

    def test_project_layout(self):
        with TemporaryDirectory() as folder, patch("core.config.ROOT", Path(folder)):
            project = prepare_project(Path(folder) / "data" / "projects", "AVG-1234ABCD")
            self.assertEqual(project, Path(folder) / "data/projects/AVG-1234ABCD")
            self.assertEqual({p.name for p in project.iterdir()}, set(ASSET_DIRS))
            self.assertEqual(prepare_project(Path(folder) / "data" / "projects", project.name), project)
            with self.assertRaises(ValueError):
                prepare_project(Path(folder) / "data" / "projects", "../escape")

    def test_checkpoint_compatibility(self):
        with TemporaryDirectory() as folder, patch("core.config.ROOT", Path(folder)):
            data = Path(folder) / "data"
            data.mkdir()
            store = SimpleNamespace(path=data / "avengent.sqlite3")
            self.assertEqual(checkpoint_path(store), data / "checkpoints.sqlite3")
            old = data / "avengent.sqlite3.checkpoints.sqlite3"
            old.touch()
            self.assertEqual(checkpoint_path(store), old)
            store.path = Path(folder) / "avengent.sqlite3"
            self.assertEqual(checkpoint_path(store), Path(folder) / old.name)
