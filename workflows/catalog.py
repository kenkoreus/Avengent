"""One durable coalescing queue per database. Only the producer runs this loop."""

import asyncio
import time

from agents.production.catalog import YouTubeOutputs
from core.logging import log
from infrastructure.artifact_catalog import Catalog


def sync_one(store, projects):
    with store.connection() as db:
        pending = db.execute(
            """SELECT task_id,generation,failures FROM catalog_pending
            WHERE due<=? ORDER BY due,rowid LIMIT 1""",
            (time.time(),),
        ).fetchone()
    if pending is None:
        return False
    key, generation, failures = pending
    try:
        entries = YouTubeOutputs(store, projects).scan(key)
        added = Catalog(store).index(entries)
    except Exception as exc:
        delay = min(300, 5 * 2 ** min(failures, 6))
        with store.connection(True) as db:
            db.execute(
                """UPDATE catalog_pending SET failures=failures+1,due=?
                WHERE task_id=? AND generation=?""",
                (time.time() + delay, key, generation),
            )
        log("catalog_retry", exc, task=key, delay=delay)
        return True
    # A new revision arriving while files were hashed must survive acknowledgement.
    with store.connection(True) as db:
        db.execute("DELETE FROM catalog_pending WHERE task_id=? AND generation=?", (key, generation))
    log("catalog_indexed", task=key, added=added)
    return True


async def sync_loop(store, projects, stop):
    while not stop.is_set():
        try:
            if await asyncio.to_thread(sync_one, store, projects):
                continue
        except Exception as exc:
            log("catalog_failed", exc)
        try:
            await asyncio.wait_for(stop.wait(), timeout=3)
        except TimeoutError:
            pass
