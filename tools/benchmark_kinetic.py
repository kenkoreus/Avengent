"""Rebuild an offline five-minute fixture with graphics and transition effects in a temporary store."""

import argparse
import asyncio
import json
import subprocess
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace

from agents.production.editor import binary, render
from agents.production.storyboard import save
from infrastructure.projects import prepare_project
from infrastructure.repositories import Store
from workflows.visual_graph import visual_tick

out = Path("reports/kinetic-benchmark").resolve()


async def delivered(*args):
    return SimpleNamespace(id=2)


async def demo(root, video, board):
    out.mkdir(parents=True, exist_ok=True)
    old = json.loads(board.read_text("utf8"))
    if abs(old["scenes"][-1]["end"] - 300) > 0.001:
        raise ValueError("Expected a 300 second storyboard")

    db = Store(root / "test.sqlite3")
    db.setup()
    key = db.create(1, "Benchmark", "")
    body = dict(
        hook=old["scenes"][0]["text"],
        scenes=[dict(narration=r["text"], visual="") for r in old["scenes"][1:]],
    )
    from core.state import WAITING

    script = json.dumps(body, ensure_ascii=False)
    with db.connection(True) as conn:
        conn.execute(
            "UPDATE tasks SET script=?,script_version=1,status=? WHERE task_id=?", (script, WAITING, key)
        )
        db.publish(conn, key, 1, 1, script, 2)
    db.decide(key, 1, 1, "approve", voice=True)
    job = db.claim_voice()
    folder = prepare_project(root, key) / "audio" / "v1"
    folder.mkdir()
    subprocess.run(
        [
            binary("ffmpeg"),
            "-v",
            "error",
            "-i",
            str(video),
            "-vn",
            "-ac",
            "1",
            "-ar",
            "48000",
            "-t",
            "300",
            str(folder / "narration.wav"),
        ],
        check=True,
        timeout=120,
    )
    scenes = [
        dict(index=i, start=r["start"], end=r["end"], text=r["text"], visual="")
        for i, r in enumerate(old["scenes"])
    ]
    save(folder / "timeline.json", dict(task=key, version=1, script_version=1, seconds=300, scenes=scenes))
    db.update_voice(job, state="WAITING_VOICE_APPROVAL", release=True, total=len(scenes), seconds=300)
    db.decide_voice(key, 1, 1, "approve")
    for _ in range(2):
        await visual_tick(db, root, delivered)
    started = time.perf_counter()
    result = render(db, root, 1, key, scratch=out, effects=True)
    from tools.acceptance_video import audit_cues

    elapsed = time.perf_counter() - started
    data = json.loads((result / "storyboard.json").read_text("utf8"))
    shots = [shot for row in data["scenes"] for shot in row["shots"]]
    if not shots or any(shot.get("engine") != "kinetic-1" for shot in shots):
        raise RuntimeError("Expected Kinetic shots")
    summary = dict(render_seconds=round(elapsed, 2), shots=len(shots), subtitles=audit_cues(result))
    save(result / "benchmark.json", summary)
    print(result, summary)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", type=Path)
    parser.add_argument("board", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as root:
        asyncio.run(demo(Path(root), args.video.resolve(), args.board))


if __name__ == "__main__":
    main()
