"""Offline production rehearsal with a supplied brief and reviewed stock IDs."""

import argparse
import asyncio
import json
import shutil
import tempfile
from pathlib import Path
from types import SimpleNamespace

from agents.production.editor import render
from agents.production.storyboard import media_slots, save, storyboard
from infrastructure.repositories import Store
from services.media.library import choose_local
from tools.review_local import build
from workflows.production_graph import render_voice_job
from workflows.visual_graph import visual_tick


async def demo(root, out, brief, reviewed):
    async def delivered(*args):
        return SimpleNamespace(id=1)

    db = Store(root / "demo.sqlite3")
    db.setup()
    key = db.create(1, brief["hook"], "")
    assets = root / key / "visuals/assets"
    assets.mkdir(parents=True)
    catalog = []
    for manifest in sorted((out / "stock").glob("*/library.json")):
        for row in json.loads(manifest.read_text("utf8")):
            if row["source"] not in reviewed:
                continue
            path = manifest.parent / row["file"]
            if path.resolve().parent != manifest.parent.resolve() or not path.resolve().is_relative_to(out):
                raise ValueError("Unsafe demo asset")
            shutil.copyfile(path, assets / path.name)
            catalog.append(dict(row, approved=True, file=path.name))
    if {r["source"] for r in catalog} != reviewed:
        raise ValueError("Reviewed footage missing")
    save(assets / "library.json", catalog)
    db.submit(key, 1, json.dumps(brief, ensure_ascii=False), 2)
    db.decide(key, 1, 1, "approve", voice=True)
    await render_voice_job(db, root, db.claim_voice())
    db.decide_voice(key, 1, 1, "approve")
    for _ in range(2):
        await visual_tick(db, root, delivered)
    args = db, root, 1, key
    source, board = storyboard(*args)
    slots = list(media_slots(board))
    count = choose_local(source, slots, slots)
    print("Slots:", len(slots), "Selected:", count, flush=True)
    output = render(*args, scratch=out, highlight=False, effects=True)
    print(build(output))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("brief", type=Path)
    parser.add_argument("--reviewed", action="append", default=[])
    opts = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        asyncio.run(
            demo(
                Path(tmp).resolve(),
                opts.brief.resolve().parent,
                json.loads(opts.brief.read_text("utf8")),
                set(opts.reviewed),
            )
        )
