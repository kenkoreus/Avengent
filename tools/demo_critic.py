"""Offline regression demo with a deliberately seeded internal camera cut."""

import json
import shutil
import tempfile
from pathlib import Path

from agents.production.editor import binary, render, run
from agents.production.review import review
from agents.production.storyboard import save, storyboard
from services.media.library import catalog, inspect
from tools.demo_mixed import OUT, ROOT, setup
from tools.review_local import build
from workflows.critic import improve


def demo(root, destination, *, controlled=False):
    args = setup(root, 1)
    folder = root / args[-1] / "visuals/assets"
    folder.mkdir(parents=True, exist_ok=True)
    urls = json.loads((ROOT / "native/sources.json").read_text())
    items = []
    clips = (("flyby.webm", 2), ("cruise.webm", 1), ("side.webm", 1), ("continuous.webm", 2))
    if controlled:
        clips = (("dropout.webm", 1), ("cruise.webm", 1))
    for name, index in clips:
        if name == "dropout.webm":
            # Same footage with a synthetic dropout between the three semantic sample points.
            run(
                folder,
                binary("ffmpeg"),
                "-v",
                "error",
                "-nostdin",
                "-ss",
                "0.736",
                "-i",
                str(OUT / "assets/cruise.webm"),
                "-t",
                "6.1",
                "-an",
                "-vf",
                "drawbox=x=0:y=0:w=iw:h=ih:color=black:t=fill:enable='between(t,1.4,2.55)'",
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
        elif name in ("side.webm", "continuous.webm"):
            run(
                folder,
                binary("ffmpeg"),
                "-v",
                "error",
                "-nostdin",
                "-ss",
                "196" if index == 1 else "0.7",
                "-i",
                str(ROOT / f"native/clip{index}.mp4"),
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
                    "dropout.webm": "Airplane flying in formation (synthetic dropout)",
                    "flyby.webm": "Airplane flying overhead and in formation",
                    "continuous.webm": "Airplane flying overhead",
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
    item, body = inspect(next(m for m in catalog(source) if m["path"].name == clips[0][0]))
    (source / item["file"]).write_bytes(body)
    save(source / "scene-1.json", dict(item, selection="metadata"))
    first = render(*args, production_id="demo")
    winner = improve(args, first, "demo", False, True)
    assert review(args, "preview", None, None) == (winner, "pending")
    result = json.loads((first / "repair.json").read_text())
    attempts = [first.parent / a["trial"] for a in result["attempts"] if a.get("trial")]
    for output in dict.fromkeys((first, winner, *attempts)):
        print(build(shutil.copytree(output, destination / output.name)))
    print((first / "repair.json").read_text())
    assert 1 <= len(attempts) <= 2
    assert any(i["code"] == "abrupt" for i in json.loads((first / "critic.json").read_text())["issues"])
    if controlled:
        assert first != winner and result["result"] == "selected"
        assert review(args, "restore", winner.name, None) == (first, "pending")
        assert review(args, "preview", None, None) == (first, "pending")
    else:
        from agents.production.critic import better

        old = json.loads((first / "critic.json").read_text())
        candidates = [p for p in attempts if better(old, json.loads((p / "critic.json").read_text()))]
        if winner == first:
            assert not candidates and result["result"] == "retained"
        else:
            assert winner in candidates and result["result"] == "selected"


if __name__ == "__main__":
    destination = Path("reports/demo-critic").resolve()
    destination.mkdir(parents=True, exist_ok=True)
    for controlled in (True, False):
        with tempfile.TemporaryDirectory(dir=destination) as tmp:
            demo(Path(tmp), destination, controlled=controlled)
