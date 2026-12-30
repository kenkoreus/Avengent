"""Compare the same edit points on two local renders without re-encoding."""

import argparse
import json
from pathlib import Path
from statistics import mean

from agents.production.editor import binary
from agents.production.motion import FPS
from agents.production.quality import motion_samples
from agents.production.storyboard import media_slots


def measure(folder):
    board = json.loads((folder / "storyboard.json").read_text("utf8"))
    cuts = [round(s["shot"]["start"] * FPS) for s in media_slots(board)][1:]
    values = motion_samples(folder, binary("ffmpeg"))
    metrics = []
    for i, cut in enumerate(cuts):
        radius = min(
            9,
            (cut - (cuts[i - 1] if i else 0)) // 2,
            ((cuts[i + 1] if i + 1 < len(cuts) else len(values)) - cut) // 2,
        )
        if radius < 1:
            raise ValueError("Shot too short")
        series = values[cut - radius : cut + radius + 1]
        metrics.append(
            dict(
                frame=cut,
                peak=round(max(series), 3),
                variation=round(mean(abs(x - y) for x, y in zip(series, series[1:])), 3),
            )
        )
    return metrics


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    args = parser.parse_args()
    before, after = measure(args.before), measure(args.after)
    if not before or [m["frame"] for m in before] != [m["frame"] for m in after]:
        parser.error("Requires matching shot boundaries")
    for old, new in zip(before, after):
        print(
            f"{old['frame'] / FPS:.2f}s   peak {old['peak']} -> {new['peak']}    variation {old['variation']} -> {new['variation']}"
        )
    for key in ("peak", "variation"):
        print("mean", key, *(round(mean(x[key] for x in data), 3) for data in (before, after)))
