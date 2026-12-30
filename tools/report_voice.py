"""Validate a VieNeu benchmark and concatenate complete scenes at duration milestones."""

import argparse
import json
import math
import wave
from array import array
from pathlib import Path


def inspect_clip(path):
    with wave.open(str(path), "rb") as wav:
        if (wav.getframerate(), wav.getsampwidth(), wav.getnchannels()) != (48000, 2, 1):
            raise ValueError(f"Unexpected audio format {path.name}")
        frames = wav.getnframes()
        samples = array("h", wav.readframes(frames))
        if len(samples) != frames or not frames:
            raise ValueError("Truncated or empty clip")
    rms = math.sqrt(sum(x * x for x in samples) / frames)
    if not rms:
        raise ValueError("Silent clip")
    gap = longest = 0
    for start in range(0, frames, 960):
        quiet = max(map(abs, samples[start : start + 960])) < 100
        gap = gap + 1 if quiet else 0
        longest = max(longest, gap)
    return dict(
        seconds=frames / 48000,
        rms_db=round(20 * math.log10(rms / 32768), 1),
        full_scale=sum(x in (-32768, 32767) for x in samples),
        quiet_s=round(longest * 0.02, 2),
    )


def join(paths, target):
    with wave.open(str(target), "wb") as output:
        output.setparams((1, 2, 48000, 0, "NONE", ""))
        for p in paths:
            with wave.open(str(p), "rb") as source:
                output.writeframes(source.readframes(source.getnframes()))


def summarize(folder):
    metrics = json.loads((folder / "metrics.json").read_text())
    rows = metrics["clips"]
    paths = [folder / f"{row['index']:03}.wav" for row in rows]
    audio = cpu = 0
    render = metrics["load_s"]
    samples = []
    for path, row in zip(paths, rows, strict=True):
        result = inspect_clip(path)
        if abs(result["seconds"] - row["seconds"]) > 0.001:
            raise ValueError("Inconsistent duration")
        row.update(result)
        audio += row["seconds"]
        cpu += row["cpu_s"]
        render += row["render_s"]
        samples.append(dict(scenes=len(samples) + 1, audio=round(audio, 3), elapsed=round(render, 3)))
    summary = dict(
        scenes=len(rows),
        audio=round(audio, 2),
        load=metrics["load_s"],
        render=round(render, 2),
        cpu_pct=round(100 * cpu / (render - metrics["load_s"]) / metrics["cores"], 2),
        peak_mb=max(r["peak_mb"] for r in rows),
        last_mb=rows[-1]["rss_mb"],
        full_scale=sum(r["full_scale"] for r in rows),
        max_quiet=max(r["quiet_s"] for r in rows),
        rms_db=[min(r["rms_db"] for r in rows), max(r["rms_db"] for r in rows)],
        milestones={},
    )
    for goal in [30, 60, 300]:
        if audio < goal * 0.95:
            continue
        sample = min(samples, key=lambda s: abs(s["audio"] - goal))
        summary["milestones"][goal] = sample
        join(paths[: sample["scenes"]], folder / f"sample_{goal}s.wav")
    (folder / "analysis.json").write_text(json.dumps(dict(summary=summary, clips=rows), indent=2))
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    print(json.dumps(summarize(parser.parse_args().folder), indent=2))
