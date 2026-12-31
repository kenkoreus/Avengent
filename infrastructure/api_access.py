"""Local operator credentials. Store only token digests, separately from snapshots."""

import hashlib
import re
import sqlite3
import time
from contextlib import closing


def digest(token):
    if not re.fullmatch(r"[A-Za-z0-9_-]{43,128}", token):
        raise ValueError("Invalid bearer format")
    return hashlib.sha256(token.encode("ascii")).digest()


class Access:
    def __init__(self, database, *, scope="legacy"):
        self.scope = scope
        self.prefix = "" if scope == "legacy" else scope + ":"
        self.path = database.with_name(database.name + ".access.sqlite3")

    def grant(self, token, agent, role, hours):
        if role not in ("viewer", "admin") or not 1 <= hours <= 720:
            raise ValueError("Invalid grant")
        key = digest(token)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS identities(
                    id INTEGER PRIMARY KEY AUTOINCREMENT, digest BLOB UNIQUE NOT NULL);
                CREATE TABLE IF NOT EXISTS grants(
                    identity INTEGER NOT NULL, agent TEXT NOT NULL, role TEXT NOT NULL,
                    expires INTEGER NOT NULL, PRIMARY KEY(identity, agent));
            """)
            db.execute("INSERT OR IGNORE INTO identities(digest) VALUES(?)", (key,))
            actor = db.execute("SELECT id FROM identities WHERE digest=?", (key,)).fetchone()[0]
            db.execute(
                "INSERT OR REPLACE INTO grants VALUES(?,?,?,?)",
                (actor, self.prefix + agent, role, int(time.time()) + hours * 3600),
            )
            return actor

    def revoke(self, actor, agent):
        with closing(sqlite3.connect(self.path.resolve().as_uri() + "?mode=rw", uri=True)) as db, db:
            return db.execute(
                "DELETE FROM grants WHERE identity=? AND agent=?", (actor, self.prefix + agent)
            ).rowcount

    def authenticate(self, token):
        try:
            key = digest(token)
        except ValueError:
            return None
        with closing(sqlite3.connect(self.path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            rows = db.execute(
                """SELECT i.id,g.agent,g.role FROM identities i
                JOIN grants g ON g.identity=i.id WHERE i.digest=? AND g.expires>?
                AND g.role IN ('viewer','admin')""",
                (key, int(time.time())),
            ).fetchall()
        rows = [
            (actor, agent.removeprefix(self.prefix), role)
            for actor, agent, role in rows
            if agent.startswith(self.prefix) and ":" not in agent.removeprefix(self.prefix)
        ]
        if not rows:
            return None
        # Discord snowflakes are positive. API event actors use a separate namespace.
        return -rows[0][0], {agent: role for _, agent, role in rows}
