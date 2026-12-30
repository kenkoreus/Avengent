"""Offline regression demo with a deliberately seeded internal camera cut."""

import json
import shutil
import tempfile
from pathlib import Path

from agents.production.editor import binary, render, run
from agents.production.storyboard import save, storyboard
from integrations.discord.video import review
from services.media.library import catalog, inspect
from tools.demo_mixed import OUT, ROOT, setup
from tools.review_local import build
from workflows.critic import improve


def demo(root, destination):
    args = setup(root, 1)
    folder = root / args[-1] / "visuals/assets"
    folder.mkdir(parents=True, exist_ok=True)
    urls = json.loads((ROOT / "native/sources.json").read_text())
    items = []
    for name, index in (("flyby.webm", 2), ("cruise.webm", 1), ("side.webm", 1)):
        if name == "side.webm":
            run(
                folder,
                binary("ffmpeg"),
                "-v",
                "error",
                "-nostdin",
                "-ss",
                "196",
                "-i",
                str(ROOT / "native/clip1.mp4"),
                "-t",
                "6.1",
                "-an",
                "-c:v",
                "libvpx-vp9",
                "-deadline",
                "realtime",
                "-cpu-used",
                "5",
                "-threads",
                "4",
                "-b:v",
                "3900k",
                name,
            )
        else:
            shutil.copyfile(OUT / "assets" / name, folder / name)
        items.append(
            dict(
                file=name,
                source=urls[f"clip{index}.mp4"],
                title={
                    "flyby.webm": "Airplane flying overhead and in formation",
                    "side.webm": "Airplane flying side view",
                    "cruise.webm": "Airplane flying in formation",
                }[name],
                creator="NASA",
                license="NASA-media",
                approved=True,
            )
        )
    save(folder / "library.json", items)
    source, _ = storyboard(*args)
    item, body = inspect(next(m for m in catalog(source) if m["path"].name == "flyby.webm"))
    (source / item["file"]).write_bytes(body)
    save(source / "scene-1.json", dict(item, selection="metadata"))
    first = render(*args, production_id="demo")
    winner = improve(args, first, "demo", False, True)
    assert review(args, "preview", None, None) == (winner, "pending")
    for output in dict.fromkeys((first, winner)):
        print(build(shutil.copytree(output, destination / output.name)))
    print((first / "repair.json").read_text())
    assert first != winner


if __name__ == "__main__":
    destination = Path("reports/demo-critic").resolve()
    destination.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination) as tmp:
        demo(Path(tmp), destination)
