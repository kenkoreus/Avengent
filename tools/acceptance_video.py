"""Offline production acceptance. Only read a selected version, never its live job."""

import asyncio
import json
import re
import sqlite3
from pathlib import Path

from agents.production.voice import spoken
from services.tts.engine import generate_scenes

ROOT = Path("reports/demo-sprint51/runs").resolve()


def source():
    with sqlite3.connect("file:avengent.sqlite3?mode=ro", uri=True) as db:
        (raw,) = db.execute(
            "SELECT script FROM script_versions WHERE task_id=? AND version=?", ("AVG-EA6648D6", 1)
        ).fetchone()
    brief = json.loads(raw)
    scenes = []
    for scene in brief["scenes"]:
        text = scene["narration"].strip()
        if not scenes and text == brief["hook"].strip():
            continue
        chunks = []
        for sentence in re.split(r"(?<=[.!?]) +", text):
            if chunks and len(chunks[-1]) + len(sentence) < 205:
                chunks[-1] += " " + sentence
            else:
                chunks.append(sentence)
        scenes.extend(dict(narration=c, visual=scene["visual"]) for c in chunks)
    return dict(hook=brief["hook"], scenes=scenes, thumbnail=brief["thumbnail"], titles=brief["titles"])


async def batch(texts, folder):
    from hashlib import sha256

    from services.tts.engine import DEFAULT_MODEL, DEFAULT_VOICE

    items = [dict(text=spoken(t)) for t in texts]
    signature = sha256(json.dumps([DEFAULT_MODEL, DEFAULT_VOICE, items]).encode()).hexdigest()
    marker = folder / "source.sha256"
    if not folder.exists():
        await generate_scenes(items, folder)
        marker.write_text(signature, encoding="ascii")
    if not marker.exists() or marker.read_text("ascii") != signature:
        raise ValueError("Stale voice inputs. Use a fresh acceptance directory.")
    data = json.loads((folder / "metrics.json").read_text())
    print(folder.name, len(texts), sum(c["seconds"] for c in data["clips"]), flush=True)


def clips(folder, texts):
    data = json.loads((folder / "metrics.json").read_text())
    return [
        (text, folder / f"{i:03}.wav", row["seconds"])
        for i, (text, row) in enumerate(zip(texts, data["clips"], strict=True), 1)
    ]


async def produce(script, base, extra):
    import time
    from types import SimpleNamespace
    from uuid import uuid4

    from agents.growth.seo import prepare
    from agents.production.editor import render
    from infrastructure.repositories import Store
    from integrations.discord.video import review
    from workflows.production_graph import render_voice_job
    from workflows.visual_graph import visual_tick

    root = ROOT / uuid4().hex[:8]
    root.mkdir()
    store = Store(root / "test.sqlite3")
    store.setup()
    key = store.create(1, script["titles"][0], "")
    # Keep the conclusion even when trimming the optional exercise.
    count = min(
        range(12, len(extra) + 1),
        key=lambda n: abs(sum(i[2] for i in base + extra[: n - 1] + extra[-1:]) - 294),
    )
    extra = extra[: count - 1] + extra[-1:]
    insert = next(i for i, row in enumerate(base) if "n8n" in row[0])
    rows = base[:insert] + extra[:count] + base[insert:]
    gap = max(0, round((300 - sum(row[2] for row in rows)) * 48000))
    if gap > 48000 * len(rows) * 0.5:
        raise ValueError("Not enough speech for five minutes")
    script["scenes"][insert - 1 : insert - 1] = [
        dict(narration=t, visual="Ví dụ giả định về đặt phòng") for t, _, _ in extra[:count]
    ]
    print("Selected", count, "example scenes", sum(row[2] for row in rows), flush=True)
    from core.state import WAITING

    body = json.dumps(script, ensure_ascii=False)
    with store.connection(True) as db:
        db.execute(
            "UPDATE tasks SET script=?,script_version=1,status=? WHERE task_id=?", (body, WAITING, key)
        )
        store.publish(db, key, 1, 1, body, 2)
    store.decide(key, 1, 1, "approve", voice=True)
    done = []

    async def cached(items, output, checkpoint_dir):
        for item in items:
            i = item["index"]
            if item["text"] != spoken(rows[i][0]) or i in done:
                raise ValueError("Incorrect clip mapping")
            import wave

            pause = gap // len(rows) + int(i < gap % len(rows))
            with (
                wave.open(str(rows[i][1]), "rb") as src,
                wave.open(str(checkpoint_dir / f"{i:03}.wav"), "wb") as out,
            ):
                out.setparams(src.getparams())
                out.writeframes(src.readframes(src.getnframes()) + bytes(2 * pause))
            done.append(i)

    async def interrupted(items, output, checkpoint_dir):
        await cached(items[:3], output, checkpoint_dir)
        raise InterruptedError

    async def delivered(*args):
        return SimpleNamespace(id=1)

    start = time.monotonic()
    try:
        await render_voice_job(store, root, store.claim_voice(), interrupted)
    except InterruptedError:
        pass
    store = Store(root / "test.sqlite3")
    store.setup()
    with store.connection(True) as db:
        db.execute("UPDATE voice_jobs SET due=0")
    await render_voice_job(store, root, store.claim_voice(), cached)
    if done != list(range(len(rows))):
        raise ValueError("Duplicate or incomplete recovery")
    import math

    from integrations.discord.voice_worker import package, voice_tick

    async def preview(job):
        for part in range(1, math.ceil(job["seconds"] / 60) + 1):
            _, files = package(root, job, part)
            try:
                if len(files[0].fp.read()) > 8_000_000:
                    raise ValueError("Voice attachment exceeds budget")
            finally:
                for f in files:
                    f.close()
        return SimpleNamespace(id=2)

    await voice_tick(store, root, preview)
    if store.voice_status(key)["message_id"] != 2:
        raise ValueError("Voice preview failed")
    store.decide_voice(key, 1, 1, "approve")
    for _ in range(2):
        await visual_tick(store, root, delivered)
    render_start = time.monotonic()
    print("Render", root.name, flush=True)
    args = store, root, 1, key
    folder = await asyncio.to_thread(render, *args)
    seconds = time.monotonic() - render_start
    if review(args, "preview", None, None)[1] != "pending":
        raise ValueError("Missing video approval gate")
    prepare(store.get(key), folder)
    report = dict(
        folder=str(folder.relative_to(ROOT)),
        scenes=len(rows),
        extra_scenes=count,
        pause_s=gap / 48000,
        recovered_clips=3,
        render_s=seconds,
        assembly_s=render_start - start,
    )
    for name in ("base", "extra"):
        data = json.loads((ROOT / name / "metrics.json").read_text())
        report[name] = dict(
            load_s=data["load_s"],
            peak_mb=max(c["peak_mb"] for c in data["clips"]),
            **{k: sum(c[k] for c in data["clips"]) for k in ("seconds", "cpu_s", "render_s")},
        )
    report["subtitles"] = audit_cues(folder)
    (root / "results.json").write_text(json.dumps(report, indent=2))
    print(report)


def milliseconds(stamp):
    h, m, s, ms = map(int, re.split("[:,]", stamp))
    return ((h * 60 + m) * 60 + s) * 1000 + ms


def audit_cues(folder):
    rows = json.loads((folder / "storyboard.json").read_text("utf8"))["scenes"]
    blocks = (folder / "voice.srt").read_text("utf8").strip().split("\n\n")
    end = 0
    speeds, durations, words = [], [], []
    edges = set()
    for n, block in enumerate(blocks, 1):
        index, timing, *lines = block.splitlines()
        start, stop = map(milliseconds, timing.split(" --> "))
        if int(index) != n or start != end or stop <= start:
            raise ValueError(f"Gap, overlap or invalid cue at {n}")
        end = stop
        edges.add(stop)
        text = " ".join(lines)
        words.extend(text.split())
        durations.append(stop - start)
        speeds.append(len(text) * 1000 / (stop - start))
    if any(round(row["end"] * 1000) not in edges for row in rows) or end != round(rows[-1]["end"] * 1000):
        raise ValueError("Missing scene boundary")
    if words != " ".join(r["text"] for r in rows).replace("<", "‹").replace(">", "›").split():
        raise ValueError("Caption text mismatch")
    return dict(
        count=len(blocks),
        words=len(words),
        duration_ms=end,
        shortest_ms=min(durations),
        under_one_second=sum(d < 1000 for d in durations),
        max_chars_s=round(max(speeds), 1),
    )


async def main():
    script = source()
    original = [script["hook"]] + [s["narration"] for s in script["scenes"]]
    example = Path(__file__).with_name("acceptance_example.txt").read_text("utf8").splitlines()
    await batch(original, ROOT / "base")
    await batch(example, ROOT / "extra")
    await produce(script, clips(ROOT / "base", original), clips(ROOT / "extra", example))


if __name__ == "__main__":
    asyncio.run(main())
