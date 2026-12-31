"""Version-scoped visibility. No provider, upload or production side effects."""

import hashlib
import tempfile
from contextlib import closing

from core.artifacts import identity
from core.state import now


def entry(metadata, location, source):
    sha = hashlib.file_digest(source, "sha256").hexdigest()
    size = source.seek(0, 2)
    key = identity("version", metadata["artifact_id"], metadata["run_id"], metadata["version"], sha)
    return dict(metadata, entry_id=key, location=location, digest=sha, size=size, indexed_at=now())


class Catalog:
    def __init__(self, store):
        self.store = store

    def index(self, entries):
        with self.store.connection(True) as db:
            db.executemany(
                """INSERT INTO artifact_versions
                (entry_id,agent_id,task_id,artifact_id,run_id,kind,version,location,digest,size,indexed_at)
                VALUES (:entry_id,:agent_id,:task_id,:artifact_id,:run_id,:kind,:version,:location,:digest,:size,:indexed_at)
                ON CONFLICT(entry_id) DO NOTHING""",
                entries,
            )
            return db.total_changes

    def page(self, agent, admin, before=None):
        with self.store.connection() as db:
            cursor = 2**63 - 1
            if before:
                found = db.execute(
                    "SELECT position FROM scoped_artifacts WHERE scope=? AND agent_id=? AND entry_id=? AND (? OR shared_at IS NOT NULL)",
                    (self.store.scope, agent, before, admin),
                ).fetchone()
                if not found:
                    raise FileNotFoundError
                cursor = found[0]
            rows = db.execute(
                """SELECT position AS cursor,entry_id,agent_id,task_id,artifact_id,run_id,kind,
                version,size,indexed_at,shared_at FROM scoped_artifacts
                WHERE scope=? AND agent_id=? AND (? OR shared_at IS NOT NULL) AND position<?
                ORDER BY position DESC LIMIT 101""",
                (self.store.scope, agent, admin, cursor),
            ).fetchall()
        results = []
        for row in rows[:100]:
            item = dict(row)
            item.pop("cursor")
            if not admin:
                for field in ("task_id", "run_id", "indexed_at"):
                    item.pop(field)
            results.append(item)
        return dict(items=results, next=rows[99]["entry_id"] if len(rows) > 100 else None)

    def visibility(self, agent, key, actor, share):
        with self.store.connection(True) as db:
            if not db.execute(
                "SELECT 1 FROM scoped_artifacts WHERE scope=? AND agent_id=? AND entry_id=?",
                (self.store.scope, agent, key),
            ).fetchone():
                raise FileNotFoundError
            stamp = now()
            updated = db.execute(
                """UPDATE artifact_versions SET shared_at=?
                 WHERE agent_id=? AND entry_id=? AND (shared_at IS NULL)=?""",
                (stamp if share else None, agent, key, share),
            )
            if updated.rowcount:
                db.execute(
                    "INSERT INTO artifact_events VALUES(?,?,?,?)",
                    (key, actor, "share" if share else "revoke", stamp),
                )

    def lookup(self, agent, key, admin):
        with self.store.connection() as db:
            row = db.execute(
                """SELECT * FROM scoped_artifacts
                WHERE scope=? AND agent_id=? AND entry_id=? AND (? OR shared_at IS NOT NULL)""",
                (self.store.scope, agent, key, admin),
            ).fetchone()
        if row is None:
            raise FileNotFoundError
        return row

    def download(self, agent, key, admin, opener):
        row = self.lookup(agent, key, admin)
        # Snapshot exactly the bytes checked. Never serve a replaced path or a compressed sibling.
        spool = tempfile.SpooledTemporaryFile(max_size=1024 * 1024)
        try:
            digest = hashlib.sha256()
            with closing(opener(row)) as stream:
                while chunk := stream.read(1024 * 1024):
                    if spool.tell() + len(chunk) > row["size"]:
                        raise FileNotFoundError
                    spool.write(chunk)
                    digest.update(chunk)
            if digest.hexdigest() != row["digest"]:
                raise FileNotFoundError
            self.lookup(agent, key, admin)
            spool.seek(0)
            return row, spool
        except BaseException:
            spool.close()
            raise
