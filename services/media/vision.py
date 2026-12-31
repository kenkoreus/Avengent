"""Local CLIP tie-breaker for approved Commons candidates."""

import json
import math
import os
import subprocess
import threading
from functools import lru_cache
from pathlib import Path

from agents.production.editor import binary
from core.runtime import interpreter
from tools.setup_vision import FILES, MODEL, ROOT, valid

PYTHON = interpreter(ROOT, ".venv-vision")
FRAME = 224 * 224 * 3
LOCK = threading.Lock()


@lru_cache(maxsize=1)
def _verified(signature):
    return all(valid(MODEL / Path(name).name, name) for name in FILES)


def available():
    try:
        stats = [(MODEL / Path(name).name).stat() for name in FILES]
        return PYTHON.is_file() and _verified(tuple((s.st_size, s.st_mtime_ns) for s in stats))
    except OSError:
        return False


def window_filter(offset, seconds):
    if not 0 <= offset <= 120:
        raise ValueError("Invalid source offset")
    return f"trim=start={offset:.3f}:duration={seconds:.3f},setpts=PTS-STARTPTS"


def sample(body, video, duration, offset=0):
    if len(body) > 8_000_000:
        raise ValueError("media limit")
    seconds = max(0.1, min(6.0, duration))
    # Keep frame zero even for clips shorter than one sampling interval.
    filters = [rf"select=isnan(prev_selected_t)+gte(t-prev_selected_t\,{seconds / 3})"] if video else []
    if video:
        filters.insert(0, window_filter(offset, seconds))
    filters += ["scale=224:224:force_original_aspect_ratio=increase:flags=bicubic", "crop=224:224"]
    proc = subprocess.run(
        [
            binary("ffmpeg"),
            "-v",
            "error",
            "-nostdin",
            "-protocol_whitelist",
            "pipe",
            "-threads",
            "2",
            "-f",
            "matroska" if video else "image2pipe",
            "-i",
            "pipe:0",
            "-map",
            "0:v:0",
            "-an",
            "-t",
            str(seconds),
            "-vf",
            ",".join(filters),
            "-fps_mode",
            "passthrough",
            "-frames:v",
            "3" if video else "1",
            "-pix_fmt",
            "rgb24",
            "-f",
            "rawvideo",
            "pipe:1",
        ],
        input=body,
        capture_output=True,
        timeout=10,
        check=True,
    )
    if len(proc.stdout) not in (FRAME, 2 * FRAME, 3 * FRAME):
        raise ValueError("no frames")
    return proc.stdout


def edge_score(pixels):
    """Mean absolute high-frequency residual on a fixed-size luminance crop."""
    from PIL import Image, ImageChops, ImageFilter, ImageStat

    image = Image.frombytes("RGB", (224, 224), pixels).convert("L")
    residual = ImageChops.difference(image, image.filter(ImageFilter.GaussianBlur(1)))
    return round(ImageStat.Stat(residual).mean[0], 3)


def peak_change(body, seconds, offset=0):
    """Measure cuts on the excerpt, not on the rest of the source."""
    import re

    result = subprocess.run(
        [
            binary("ffmpeg"),
            "-nostdin",
            "-v",
            "error",
            "-protocol_whitelist",
            "pipe",
            "-threads",
            "2",
            "-f",
            "matroska",
            "-i",
            "pipe:0",
            "-an",
            "-t",
            str(max(0.1, min(seconds, 6))),
            "-vf",
            window_filter(offset, max(0.1, min(seconds, 6)))
            + ",fps=10,scale=160:90,signalstats,metadata=print:key=lavfi.signalstats.YDIF:file=-",
            "-f",
            "null",
            "-",
        ],
        input=body,
        capture_output=True,
        timeout=12,
        check=True,
    )
    values = [float(val) for val in re.findall(rb"lavfi.signalstats.YDIF=([0-9.eE+-]+)", result.stdout)]
    if len(values) < 2:
        raise ValueError("No measurable motion")
    return round(max(values[1:]), 3)


def inspect_source(body, video, duration, offset=0):
    from statistics import median

    from core.exceptions import InvalidAction

    try:
        frames = sample(body, video, duration, offset)
        if video:
            peak = peak_change(body, duration, offset)
    except (InvalidAction, OSError, subprocess.SubprocessError, ValueError):
        return {"state": "unavailable"}
    values = [edge_score(frames[i : i + FRAME]) for i in range(0, len(frames), FRAME)]
    score = median(values)
    # A deliberately conservative warning. Flat illustrations can also have few edges.
    result = {"state": "soft" if score < 1.0 else "ok", "edge_score": score, "samples": len(values)}
    from PIL import Image, ImageChops, ImageStat

    samples = [
        Image.frombytes("RGB", (224, 224), frames[i : i + FRAME]).convert("L")
        for i in range(0, len(frames), FRAME)
    ]
    clipped = max(max(sum(h[:8]), sum(h[248:])) / (224 * 224) for h in (im.histogram() for im in samples))
    result["clipped_fraction"] = round(clipped, 4)
    if clipped > 0.95 and result["state"] == "ok":
        result["state"] = "clipped"
    if video:
        deltas = [ImageStat.Stat(ImageChops.difference(a, b)).mean[0] for a, b in zip(samples, samples[1:])]
        result["motion"] = bool(deltas and median(deltas) >= 1.5)
        result["max_luma_delta"] = peak
        if peak > 35:
            result["state"] = "abrupt"
    return result


@lru_cache(maxsize=1)
def _verified_multi(signature):
    from tools.setup_multilingual import FILES as files

    return all(valid(MODEL / "multilingual" / Path(name).name, name, files) for name in files)


def multilingual():
    from tools.setup_multilingual import FILES as files

    try:
        stats = [(MODEL / "multilingual" / Path(name).name).stat() for name in files]
        return available() and _verified_multi(tuple((s.st_size, s.st_mtime_ns) for s in stats))
    except OSError:
        return False


def aesthetic_available():
    from tools.setup_aesthetic import FILES as files
    from tools.setup_aesthetic import NAME

    try:
        return valid(MODEL / NAME, NAME, files)
    except OSError:
        return False


def evaluate(prompt, frames):
    use = isinstance(prompt, dict) and aesthetic_available()
    rows = scores(dict(prompt, aesthetic=True) if use else prompt, frames)
    if use:
        ratings = rows.pop()
        if len(ratings) != sum(len(f) // FRAME for f in frames) or not all(math.isfinite(v) for v in ratings):
            raise ValueError("Invalid aesthetic predictions")
        return rows, ratings
    return rows, None


@lru_cache(maxsize=2)
def _story_verified(encoder, signature):
    return all(valid(encoder.MODEL / Path(name).name, name, encoder.FILES) for name in encoder.FILES)


def scores(queries, frames):
    story = isinstance(queries, dict) and queries.get("mode") == "idea_similarity"
    folder = MODEL
    if story:
        if queries.get("encoder") == "nli":
            from tools import setup_story_nli as encoder
        else:
            from tools import setup_story as encoder
        folder = encoder.MODEL
        stats = [(folder / Path(name).name).stat() for name in encoder.FILES]
        if not _story_verified(encoder, tuple((s.st_size, s.st_mtime_ns) for s in stats)):
            raise ValueError("Invalid story encoder")
    if isinstance(queries, dict) and queries.get("aesthetic") and not aesthetic_available():
        raise ValueError("Missing aesthetic model")
    if isinstance(queries, dict) and not story and not multilingual():
        raise ValueError("Missing multilingual encoder")
    env = {
        k: v
        for k, v in os.environ.items()
        if k.upper() in {"SYSTEMROOT", "TEMP", "TMP", "USERPROFILE", "LOCALAPPDATA"}
    }
    env["TOKENIZERS_PARALLELISM"] = "false"
    proc = subprocess.run(
        [str(PYTHON), "-I", str(Path(__file__).with_name("clip_worker.py")), str(folder)],
        env=env,
        input=json.dumps(queries).encode() + b"\n" + b"".join(frames),
        capture_output=True,
        check=True,
        timeout=30 if story and queries.get("encoder") == "nli" else 10 if story else 40,
    )
    return json.loads(proc.stdout)


def choose(candidates, term, duration):
    """Preserve metadata order on unavailable inference. Scores are not probabilities."""
    if not LOCK.acquire(blocking=False):
        return candidates[0], "busy"
    try:
        if not available():
            return candidates[0], "unavailable"
        frames = [
            sample(data, item.get("kind") == "video", duration, item.get("source_start", 0))
            for item, data in candidates
        ]
        prompt = term if isinstance(term, dict) else [term]
        pair = term.get("sequence") if isinstance(term, dict) else None
        if pair:
            prompt = dict(term, narration=term["narration"] + pair)
        rows, ratings = evaluate(prompt, frames)
        if pair:
            from services.media.actions import evidence

            start = len(term["narration"])
            first, last = rows[start : start + 2]
            rows = rows[:start] + rows[start + 2 :]
        from services.media.context import contrast

        if not rows:
            raise ValueError("No scores")
        values = rows[0]
        conflicts = None
        if isinstance(term, dict) and term.get("hints"):
            values, conflicts = contrast(rows, len(term["hints"]))
        if len(values) != sum(len(f) // FRAME for f in frames) or not all(math.isfinite(x) for x in values):
            raise ValueError("score mismatch")
        offset = 0
        means = []
        beauty = []
        allowed = []
        order = {}
        for frame in frames:
            n = len(frame) // FRAME
            window = values[offset : offset + n]
            if pair and n >= 3:
                order[len(means)] = evidence(first[offset : offset + n], last[offset : offset + n])
            if not n:
                raise ValueError("Empty sample")
            if not conflicts or not set.intersection(*conflicts[offset : offset + n]):
                allowed.append(len(means))
            means.append(
                0.7 * sum(window) / n + 0.3 * min(window) if isinstance(term, dict) else sum(window) / n
            )
            beauty.append(sum(ratings[offset : offset + n]) / n if ratings else 0)
            offset += n
        # Only use aesthetics to break close semantic ties.
        if not allowed:
            return candidates[0], "context_conflict"
        best = max(means[i] for i in allowed)
        shortlist = [i for i in allowed if means[i] >= best - 0.008]

        def rank(i):
            state = order.get(i, {}).get("state")
            bonus = {"consistent": 0.008, "reverse": -0.008}.get(state, 0)
            return means[i] + 0.005 * beauty[i] + bonus

        winner = max(shortlist, key=rank)
        item, data = candidates[winner]
        info = dict(
            model="CLIP-B32-int8",
            basis="narration" if isinstance(term, dict) else "query",
            **{
                "context_score"
                if isinstance(term, dict) and len(term.get("hints") or []) > 1
                else "similarity": round(means[winner], 4)
            },
            competing_shots=len(term["narration"]) - 1 if isinstance(term, dict) else 0,
            laion=round(beauty[winner], 3) if ratings else None,
            visual_hint=bool(isinstance(term, dict) and term.get("hints")),
            frames=len(frames[winner]) // FRAME,
            candidates=len(means),
        )
        if winner in order:
            info["action_order"] = order[winner]
        return (dict(item, vision=info), data), "scored"
    except (ValueError, TypeError, OSError, subprocess.SubprocessError):
        return candidates[0], "failed"
    finally:
        LOCK.release()
