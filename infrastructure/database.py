"""Synchronous business transactions. Call from asyncio.to_thread."""

import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path

from core.state import WAITING

SCHEMA = Path(__file__).with_name("schema.sql")


class Database:
    def __init__(self, path, engine="legacy", *, scope="legacy"):
        self.scope = scope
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

    def bind_production(self):
        """The Discord worker, memory and OAuth adapters still serve one channel per DB."""
        with self.connection(True) as db:
            bound = db.execute("SELECT scope FROM production_channel").fetchone()
            if bound and bound[0] != self.scope:
                raise ValueError("AVENGENT_CHANNEL")
            if db.execute(
                """SELECT 1 FROM tasks t LEFT JOIN task_channels c USING(task_id)
                    WHERE coalesce(c.scope,'legacy')<>? LIMIT 1""",
                (self.scope,),
            ).fetchone():
                raise ValueError("AVENGENT_CHANNEL")
            if not bound:
                if self.scope != "legacy" and db.execute("SELECT 1 FROM channel_memory LIMIT 1").fetchone():
                    raise ValueError("AVENGENT_CHANNEL")
                db.execute("INSERT INTO production_channel VALUES(1,?)", (self.scope,))

    def setup_catalog(self):
        with self.connection() as db:
            db.executescript(SCHEMA.with_name("artifact_catalog.sql").read_text(encoding="utf8"))

    def setup(self):
        self.setup_catalog()
        with self.connection() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript(SCHEMA.read_text(encoding="utf-8"))
            return db.execute(
                "SELECT task_id,script_version FROM tasks WHERE status=?", (WAITING,)
            ).fetchall()
