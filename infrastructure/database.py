"""Synchronous business transactions. Call from asyncio.to_thread."""

import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path

from core.state import WAITING

SCHEMA = Path(__file__).with_name("schema.sql")


class Database:
    def __init__(self, path, engine="legacy"):
        if engine not in ("legacy", "langgraph"):
            raise ValueError("WORKFLOW_ENGINE")
        self.path = path
        self.engine = engine

    @contextmanager
    def connection(self, write=False):
        with closing(sqlite3.connect(self.path, timeout=5)) as db, db:
            db.row_factory = sqlite3.Row
            if write:
                db.execute("BEGIN IMMEDIATE")
            yield db

    def setup(self):
        with self.connection() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript(SCHEMA.read_text(encoding="utf-8"))
            return db.execute(
                "SELECT task_id,script_version FROM tasks WHERE status=?", (WAITING,)
            ).fetchall()
