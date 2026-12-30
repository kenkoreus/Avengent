"""Re-render a graphics-only demonstration from an existing edit and its AAC track."""

import argparse
import json
import shutil
from pathlib import Path

from agents.production.editor import binary, run, stream_frames, video_options
from agents.production.kinetic import Composition, GraphicSequence, frames
from agents.production.motion_art import stage_shots
from agents.production.quality import review_render
from agents.production.storyboard import save
from tools.review_local import build


def remix(source, target):
    source = source.resolve()
    target = target.resolve()
    board = json.loads((source / "storyboard.json").read_text("utf8"))
    report = json.loads((source / "quality.json").read_text("utf8"))
    if report["media"]["video"] or report["media"]["photo"] or report["visual_mode"] != "textless":
        raise ValueError("Only textless graphics demos are supported")
    shots = []
    for row in board["scenes"]:
        stage_shots(row["shots"])
        shots.extend(row["shots"])
    target.mkdir(parents=True)
    for name in ("voice.ass", "voice.srt", "credits.txt"):
        shutil.copyfile(source / name, target / name)
    save(target / "storyboard.json", board)
    sequence = GraphicSequence()
    art = (Composition(s, i, len(shots), sequence=sequence, textless=True) for i, s in enumerate(shots))
    ff = binary("ffmpeg")
    stream_frames(
        target,
        frames(shots, art),
        ff,
        "-v",
        "error",
        "-nostdin",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-video_size",
        "1920x1080",
        "-framerate",
        "30",
        "-i",
        "pipe:0",
        "-i",
        str(source / "video.mp4"),
        "-map",
        "0:v",
        "-map",
        "1:a",
        "-vf",
        "subtitles=voice.ass",
        *video_options(),
        "-c:a",
        "copy",
        "-movflags",
        "+faststart",
        "video.mp4",
    )
    info = json.loads(
        run(target, binary("ffprobe"), "-v", "error", "-show_streams", "-of", "json", "video.mp4")
    )
    save(target / "probe.json", info)
    review_render(target, ff, info, shots, report)
    print(build(target), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("target", type=Path)
    options = parser.parse_args()
    remix(options.source, options.target)
