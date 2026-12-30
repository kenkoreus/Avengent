"""Offline illustration of the mixed-media path using the available NASA demo originals."""

import json
import shutil
import tempfile
from pathlib import Path

from agents.production.editor import binary, render, run
from agents.production.storyboard import media_slots, save, storyboard
from agents.production.visual import build, plan_job
from infrastructure.repositories import Store
from services.media.library import choose_local
from tools.review_local import build as page

ROOT = Path("reports/demo-flight").resolve()
OUT = Path("reports/demo-mixed").resolve()


def prepare_assets(folder):
    folder.mkdir(parents=True, exist_ok=True)
    urls = json.loads((ROOT / "native/sources.json").read_text())
    credits = (ROOT / "credits.txt").read_text("utf8").splitlines()
    titles = list(json.loads((ROOT / "photos.json").read_text("utf8")).values())
    items = []
    for name, index, offset, title in (
        ("roll", 0, 3, "Airplane runway taxi front view"),
        ("takeoff", 0, 14, "Airplane runway takeoff side view"),
        ("cruise", 1, 137, "Airplane flying in formation"),
        ("side", 1, 196, "Airplane flying side view"),
        ("flyby", 2, 7, "Airplane flying overhead and in formation"),
    ):
        f = folder / (name + ".webm")
        source = f"clip{index}.mp4"
        if not f.exists():
            run(
                folder,
                binary("ffmpeg"),
                "-nostdin",
                "-v",
                "error",
                "-n",
                "-ss",
                str(offset),
                "-i",
                str(ROOT / "native" / source),
                "-t",
                "10" if name in ("roll", "cruise", "side") else "6.1",
                "-map",
                "0:v:0",
                "-an",
                "-codec:v",
                "libvpx-vp9",
                "-deadline",
                "realtime",
                "-cpu-used",
                "5",
                "-threads",
                "4",
                "-row-mt",
                "1",
                "-b:v",
                "3900k",
                "-pix_fmt",
                "yuv420p",
                f.name,
            )
        items.append(
            dict(
                file=f.name,
                source=urls[source],
                title=title,
                creator="NASA",
                license="NASA-media",
                approved=True,
            )
        )
    for index in (0, 30, 33, 34, 39, 42, 46, 48):
        name = f"pic{index}.jpg"
        source = urls[name]
        key = source.split("/")[-2]
        author = next(line.split(" · ")[0] for line in credits if line.endswith("/" + key))
        shutil.copyfile(ROOT / "native" / name, folder / name)
        items.append(
            dict(
                file=name,
                source=source,
                title=titles[index][0],
                creator=author,
                license="NASA-media",
                approved=True,
            )
        )
    save(folder / "library.json", items)


def setup(root, count=3):
    db = Store(root / "demo.sqlite3")
    db.setup()
    key = db.create(1, "Chuyển động của máy bay", "")
    rows = json.loads((ROOT / "timeline.json").read_text("utf8"))[:count]
    directions = [
        "[question] Máy bay trên không [video: airplane flying]",
        "[detail] Bánh xe [video: airplane runway taxi] | [focus] Cất cánh [video: airplane runway takeoff] | [focus] Máy bay [photo: science flight]",
        "[detail] Mô hình cánh [photo: wing wind tunnel] | [steps] Dòng khí quanh cánh [graphic] | [focus] Dòng khí [graphic]",
    ]
    for i, row in enumerate(rows):
        row.update(index=i, visual=directions[i])
    db.submit(key, 1, json.dumps(dict(scenes=rows), ensure_ascii=False), 2)
    db.decide(key, 1, 1, "approve", voice=True)
    job = db.claim_voice()
    audio = root / key / "audio/v1"
    audio.mkdir(parents=True)
    seconds = rows[-1]["end"]
    run(
        audio,
        binary("ffmpeg"),
        "-v",
        "error",
        "-nostdin",
        "-i",
        str(ROOT / "voice.wav"),
        "-t",
        str(seconds),
        "-ar",
        "48000",
        "-ac",
        "1",
        "-c:a",
        "pcm_s16le",
        "narration.wav",
    )
    save(audio / "timeline.json", dict(task=key, script_version=1, version=1, seconds=seconds, scenes=rows))
    db.update_voice(job, state="WAITING_VOICE_APPROVAL", release=True, total=len(rows), seconds=seconds)
    db.decide_voice(key, 1, 1, "approve")
    visual = db.claim_visual()
    folder = build(root, visual, plan_job(root, visual))
    db.finish_visual(visual, "VISUAL_READY", revision=folder.name)
    return db, root, 1, key


def demo(root):
    db, root, _, key = setup(root)
    prepare_assets(root / key / "visuals/assets")
    args = db, root, 1, key
    source, board = storyboard(*args)
    slots = list(media_slots(board))
    print("Selected", choose_local(source, slots, slots), flush=True)
    output = render(*args, scratch=OUT)
    print(page(output), flush=True)


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=OUT) as tmp:
        demo(Path(tmp))
