"""Stopped-host snapshots. Restore only into a new directory, never over live data."""

import argparse
import hashlib
import json
import shutil
import sqlite3
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace

from core.checkpoints import checkpoint_path
from core.config import ROOT
from core.runtime import lock_process, production_lock
from infrastructure.storage import project_root


def inventory(root):
    result = {}
    for path in root.rglob("*"):
        if path.is_symlink() or path.is_junction():
            raise ValueError("Linked files are not supported")
        if path.is_file() and path != root / "snapshot.json":
            if path.name.startswith(".env") or path.name in {
                "credentials.json",
                "youtube-token.json",
                "analytics-token.json",
            }:
                raise ValueError("Credentials must be kept outside project media")
            with path.open("rb") as stream:
                result[path.relative_to(root).as_posix()] = hashlib.file_digest(stream, "sha256").hexdigest()
    return result


def copy_database(source, target):
    with closing(sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        with closing(sqlite3.connect(target)) as out:
            db.backup(out)
            out.execute("PRAGMA journal_mode=DELETE")
            if out.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
                raise ValueError("Invalid snapshot database")


def transfer(destination, *, database=None, projects=None, snapshot=None):
    destination = destination.absolute()
    origin = snapshot if snapshot is not None else projects
    if not origin.is_dir() or destination.resolve().is_relative_to(origin.resolve()):
        raise ValueError("Invalid source or nested destination")
    destination.mkdir(mode=0o700, exist_ok=False)
    # A failed transfer leaves no completion marker and cannot replace a working installation.
    if snapshot is None:
        if database.resolve().is_relative_to(projects.resolve()):
            raise ValueError("Keep database outside project media")
        checkpoint = checkpoint_path(SimpleNamespace(path=database))
        copy_database(database, destination / "avengent.sqlite3")
        if checkpoint.exists():
            copy_database(checkpoint, destination / "checkpoints.sqlite3")
        before = inventory(projects)
        shutil.copytree(projects, destination / "projects", symlinks=True)
        if before != inventory(destination / "projects"):
            raise ValueError("Project files changed")
        data = dict(version=1, files=inventory(destination))
        with (destination / "snapshot.json").open("x", encoding="utf8") as f:
            json.dump(data, f)
    else:
        actual = inventory(snapshot)
        expected = json.loads((snapshot / "snapshot.json").read_text("utf8"))
        if expected != dict(version=1, files=actual) or "avengent.sqlite3" not in actual:
            raise ValueError("Incomplete or damaged snapshot")
        for name in ("avengent.sqlite3", "checkpoints.sqlite3", "projects"):
            source = snapshot / name
            if name == "projects":
                shutil.copytree(source, destination / name, symlinks=True)
            elif source.exists():
                shutil.copyfile(source, destination / name)
        if inventory(destination) != actual:
            raise ValueError("Restore mismatch")
        # Outside the default data directory the checkpoint resolver uses the legacy suffix.
        saved = destination / "checkpoints.sqlite3"
        if saved.exists():
            target = checkpoint_path(SimpleNamespace(path=destination / "avengent.sqlite3"))
            if target != saved:
                saved.rename(target)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(required=True)
    backup = commands.add_parser("backup")
    backup.add_argument("database", type=Path)
    backup.add_argument("destination", type=Path)
    restore = commands.add_parser("restore")
    restore.add_argument("snapshot", type=Path)
    restore.add_argument("destination", type=Path)
    args = cli.parse_args()
    try:
        with (ROOT / "data/start.lock").open("a+b") as handle:
            lock_process(handle)
            if hasattr(args, "database"):
                with production_lock(args.database):
                    transfer(projects=project_root(), **vars(args))
            else:
                transfer(**vars(args))
    except Exception as exc:
        raise SystemExit(
            f"Snapshot operation failed: {type(exc).__name__}. Check stopped host and paths."
        ) from None
    print("Completed. Keep this directory private.")
