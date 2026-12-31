"""Optional offline Vietnamese word alignment. Times are relative centiseconds."""

import json
import os
import subprocess
from pathlib import Path

from core.runtime import interpreter
from services.media.captions import timestamp
from services.tts.audio import spoken

ROOT = Path(__file__).resolve().parents[2]


def intervals(result, count, duration):
    starts, score = result
    if not 0.35 <= score <= 1 or len(starts) != count or not starts:
        return []
    if any(type(t) is not int for t in starts) or not 0 <= starts[0] <= 40:
        return []
    if starts[-1] >= duration or any(b <= a for a, b in zip(starts, starts[1:])):
        return []
    # Avoid flashes shorter than three frames at 30 fps. Keep reliable onsets.
    anchors = [(0, 0)]
    for i, t in enumerate(starts[1:], 1):
        if t - starts[anchors[-1][1]] >= 10 and duration - t >= 10:
            anchors.append((t, i))
    if (count > 1 and len(anchors) == 1) or duration - starts[0] < 10:
        return []
    anchors.append((duration, count))
    groups = [(a, b, i, j) for (a, i), (b, j) in zip(anchors, anchors[1:])]
    if any(j - i > 2 for _, _, i, j in groups):
        return []
    return groups


def align(body, audio):
    python = interpreter(ROOT, ".venv-align")
    model = ROOT / "data/models/align/base.pt"
    if not python.is_file() or not model.is_file():
        return {}, "unavailable"
    cues = []
    for block in body.strip().split("\n\n"):
        _, timing, *lines = block.splitlines()
        start, end = (round(timestamp(x) / 10) for x in timing.split(" --> "))
        cues.append((start, end, [spoken(w) for w in " ".join(lines).split()]))
    try:
        process = subprocess.run(
            [str(python), "-I", str(ROOT / "services/tts/align_worker.py"), str(model), str(audio.resolve())],
            input=json.dumps(cues).encode(),
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            env={
                k: v
                for k, v in os.environ.items()
                if k.upper() in {"SYSTEMROOT", "TEMP", "TMP", "USERPROFILE", "LOCALAPPDATA"}
            },
            timeout=min(900, 60 + 5 * len(cues)),
            check=True,
        )
        rows = json.loads(process.stdout)
        matches = {}
        for i, ((start, end, words), row) in enumerate(zip(cues, rows, strict=True)):
            if row and (groups := intervals(row, len(words), end - start)):
                matches[i] = groups
        return matches, "ok" if len(matches) == len(cues) else "partial" if matches else "low_confidence"
    except subprocess.TimeoutExpired:
        return {}, "timeout"
    except (OSError, subprocess.SubprocessError, ValueError, TypeError, IndexError):
        return {}, "worker_failed"
