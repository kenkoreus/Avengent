"""Audit an existing AVENGENT render offline, writing only to a new review directory."""

import argparse
import json
import math
import re
import shutil
from fractions import Fraction
from pathlib import Path

from agents.production.critic import analyze
from agents.production.editor import binary, run
from agents.production.quality import motion_samples
from tools.review_local import build


def from_edl(board, edits, fps):
    """Associate older scene transcripts with the recorded cut list by midpoint."""
    rows = board["scenes"]
    if not rows or not edits:
        raise ValueError("Missing edit list")
    scenes = [
        dict(row, scene=i, shots=[], local={"shots": True}, asset=None) for i, row in enumerate(rows, 1)
    ]
    previous = 0
    for edit in edits:
        start, end = edit["start"], edit["end"]
        if not (math.isfinite(end) and end > start and abs(start - previous) <= 0.5 / fps):
            raise ValueError("Invalid cut timing")
        previous = end
        scene = next((r for r in scenes if r["start"] <= (start + end) / 2 < r["end"]), None)
        if scene is None:
            raise ValueError("Cut outside transcript")
        tag = edit["kind"]
        asset = None
        if re.fullmatch(r"v[0-9]+:[0-9]+(?:[.][0-9]+)?|p[0-9]+", tag):
            asset = dict(file=tag, kind="video" if tag.startswith("v") else "image")
        if not scene["shots"]:
            scene["asset"] = asset
        scene["shots"].append(dict(start=start, end=end, selected=asset))
    for row in scenes:
        cuts = row["shots"]
        if (
            not cuts
            or abs(cuts[0]["start"] - row["start"]) > 1 / fps
            or abs(cuts[-1]["end"] - row["end"]) > 1 / fps
        ):
            raise ValueError("Edit list does not match transcript")
    return dict(board, scenes=scenes)


def audit_copy(source, destination):
    source = source.resolve()
    for name in ("video.mp4", "quality.json", "storyboard.json"):
        if not (source / name).is_file():
            raise FileNotFoundError(name)
    probe = json.loads(
        run(
            source,
            binary("ffprobe"),
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=avg_frame_rate",
            "-of",
            "json",
            "video.mp4",
        )
    )
    fps = Fraction(probe["streams"][0]["avg_frame_rate"])
    if fps.denominator != 1 or not 1 <= fps <= 120:
        raise ValueError("Expected integer frame rate")
    board = json.loads((source / "storyboard.json").read_text("utf-8-sig"))
    if all("shots" not in row for row in board["scenes"]):
        board = from_edl(board, json.loads((source / "edl.json").read_text("utf-8-sig")), int(fps))
    quality = json.loads((source / "quality.json").read_text("utf8"))
    destination.mkdir(parents=True, exist_ok=False)
    (destination / "storyboard.json").write_text(json.dumps(board, ensure_ascii=False), "utf8")
    for name in ("video.mp4", "quality.json", "voice.srt", "repair.json"):
        if (source / name).is_file():
            shutil.copyfile(source / name, destination / name)
    report = analyze(destination, board, quality, motion_samples(destination, binary("ffmpeg")), int(fps))
    build(destination)
    return dict(
        revision=destination.name,
        semantic=report["semantic_check"],
        basis=report.get("basis"),
        frames=report["frames_checked"],
        caption_frames=report.get("caption_frames", 0),
        captions=report["captions"],
        graphics=report["graphics"].get("semantic_check"),
        graphic_frames=report["graphics"].get("frames_checked", 0),
        motion=report["motion_review"],
        issues=[f["code"] for f in report["issues"]],
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    parser.add_argument("sources", type=Path, nargs="+")
    args = parser.parse_args()
    for source in args.sources:
        print(json.dumps(audit_copy(source, args.destination / source.resolve().name)), flush=True)
