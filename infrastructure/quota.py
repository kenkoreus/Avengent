"""Internal limits shared across workers. All writes use the caller's SQLite transaction."""

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

PACIFIC = ZoneInfo("America/Los_Angeles")


def window(stamp):
    local = datetime.fromisoformat(stamp).astimezone(PACIFIC)
    start = local.replace(hour=0, minute=0, second=0, microsecond=0)
    return start.astimezone(timezone.utc), (start + timedelta(days=1)).astimezone(timezone.utc)


def daily_used(db, stamp):
    start, end = window(stamp)
    # Old calls have only a UTC date. Count both overlapping UTC dates conservatively.
    return db.execute(
        """SELECT count(*) FROM calls c LEFT JOIN quota_windows q ON q.call_id=c.id
        WHERE c.day BETWEEN ? AND ? AND (q.call_id IS NULL OR (q.started>=? AND q.started<?))""",
        (start.date().isoformat(), end.date().isoformat(), start.timestamp(), end.timestamp()),
    ).fetchone()[0]


def minute_used(db, stamp):
    cutoff = datetime.fromisoformat(stamp).timestamp() - 60
    return db.execute(
        """SELECT count(*),coalesce(sum(q.tokens),0)
        FROM quota_windows q WHERE q.started>=?""",
        (cutoff,),
    ).fetchone()
