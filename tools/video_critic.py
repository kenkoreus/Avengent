"""Run local review on an existing AVENGENT render. Never changes approval status."""

import argparse
import json
from pathlib import Path

from agents.production.critic import analyze
from agents.production.editor import binary
from agents.production.motion import FPS
from agents.production.quality import motion_samples
from tools.review_local import build


def review(folder):
    board = json.loads((folder / "storyboard.json").read_text("utf8"))
    quality = json.loads((folder / "quality.json").read_text("utf8"))
    data = analyze(folder, board, quality, motion_samples(folder, binary("ffmpeg")), FPS)
    build(folder)
    print(
        folder.name,
        data["semantic_check"],
        data["frames_checked"],
        [(f["code"], f["at"]) for f in data["issues"]],
        flush=True,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folders", type=Path, nargs="+")
    for path in parser.parse_args().folders:
        review(path)
