"""Read-only, single-task semantic lookup. Results are leads for human review."""

import argparse
import json
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path


def search(db, task, query, *, clock=None, scorer=None):
    if not 1 <= len(query.strip()) <= 500:
        raise ValueError("Expected 1-500 characters")
    clock = clock or datetime.now(timezone.utc)
    rows = db.execute(
        """SELECT url,fetched,excerpt FROM sources
        WHERE task_id=? AND status='OK' ORDER BY fetched DESC,url LIMIT 16""",
        (task,),
    )
    passages = []
    for url, fetched, text in rows:
        try:
            stamp = datetime.fromisoformat(fetched)
            due = stamp + timedelta(days=30)
            if not stamp <= clock < due:
                continue
        except (ValueError, TypeError, OverflowError):
            continue
        for i in range(0, min(1100, len(text)), 300):
            excerpt = text[i : i + 360].strip()
            if excerpt:
                passages.append(dict(url=url, fetched=fetched, recheck=due.isoformat(), excerpt=excerpt))
    if not passages:
        return []
    if scorer is None:
        from services.media.vision import scores

        scorer = scores
    values = scorer(dict(mode="text_similarity", narration=[query] + [p["excerpt"] for p in passages]), [])
    ranked = sorted(zip(values, passages, strict=True), key=lambda pair: pair[0], reverse=True)
    results = {}
    for value, passage in ranked:
        results.setdefault(passage["url"], dict(passage, similarity=round(value, 4)))
    return list(results.values())[:3]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, required=True)
    parser.add_argument("--task", required=True)
    parser.add_argument("--query", required=True)
    args = parser.parse_args()
    with closing(sqlite3.connect(args.db.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        result = search(db, args.task, args.query)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
