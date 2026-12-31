"""Bounded measurements on rendered images. No network or speech recognition."""

import math
import subprocess
from statistics import median

from PIL import Image, ImageChops, ImageFilter, ImageStat

from agents.production.shot_review import cue_queries, sample_times, score_cues


def portrait(raw):
    pic = Image.frombytes("RGB", (224, 224), raw)
    gray = pic.convert("L")
    hist = gray.histogram()
    exposure = 1 - (sum(hist[:10]) + sum(hist[246:])) / (224**2)
    contrast = min(1, ImageStat.Stat(gray).stddev[0] / 48)
    detail = min(
        1, ImageStat.Stat(ImageChops.difference(gray, gray.filter(ImageFilter.GaussianBlur(1.5)))).mean[0] / 4
    )
    # Compact luminance signature and mean colour for near-duplicate checks.
    small = gray.resize((9, 8))
    bits = sum(
        (small.getpixel((x, y)) > small.getpixel((x + 1, y))) << (9 * y + x)
        for y in range(8)
        for x in range(8)
    )
    return round(35 * exposure + 30 * contrast + 35 * detail), bits, ImageStat.Stat(pic).mean


def similar(a, b):
    return (a[1] ^ b[1]).bit_count() <= 5 and max(abs(x - y) for x, y in zip(a[2], b[2])) <= 14


def frame(folder, at, *, wide=False):
    from agents.production.editor import binary

    raw = subprocess.run(
        [
            binary("ffmpeg"),
            "-nostdin",
            "-v",
            "error",
            "-threads",
            "2",
            "-ss",
            str(at),
            "-i",
            "video.mp4",
            "-frames:v",
            "1",
            "-an",
            "-vf",
            "crop=iw:trunc(ih*0.75/2)*2:0:0,scale=224:224"
            if wide
            else "crop=iw:trunc(ih*0.75/2)*2:0:0,scale=224:224:force_original_aspect_ratio=increase,crop=224:224",
            "-pix_fmt",
            "rgb24",
            "-f",
            "rawvideo",
            "pipe:1",
        ],
        cwd=folder,
        capture_output=True,
        check=True,
        timeout=10,
    ).stdout
    if len(raw) != 224 * 224 * 3:
        raise ValueError("Missing review frame")
    return raw


def graphic_audit(folder, slots, issue, *, cues=None):
    """Compare rendered graphics across scenes without scoring diagrams as photographs."""
    graphics = [s for s in slots if not s.get("asset") and not s.get("pinned")]
    samples = (
        graphics
        if len(graphics) <= 12
        else [graphics[round(i * (len(graphics) - 1) / 11)] for i in range(12)]
    )
    report = dict(total=len(graphics), checked=0, frames=0)
    flags = []
    history = []
    inputs = []
    for slot in graphics:
        shot = slot["shot"]
        if (shot.get("graphic_review") or {}).get("reason") == "review_conflict":
            flags.append(issue("direction_conflict", shot["start"], slot["key"]))
    for slot in samples:
        shot = slot["shot"]
        start = shot["start"]
        try:
            pixels = [frame(folder, t, wide=True) for t in sample_times(shot)]
            frames = [Image.frombytes("RGB", (224, 224), raw).resize((96, 40)) for raw in pixels]
            if cues is not None and slot.get("narration"):
                inputs.append((slot, pixels))
        except (ValueError, OSError, subprocess.SubprocessError):
            report["failed"] = True
            break
        report["checked"] += 1
        report["frames"] += len(frames)
        for other, past in reversed(history):
            if other["scene"] == slot["scene"]:
                continue
            differences = [
                max(ImageStat.Stat(ImageChops.difference(a, b)).mean) for a, b in zip(frames, past)
            ]
            if median(differences) <= 3 and max(differences) <= 6:
                flags.append(
                    dict(
                        issue("graphic_repeat", start, slot["key"]),
                        alternative=other["key"],
                        pixel_delta=round(median(differences), 2),
                    )
                )
                break
        history.append((slot, frames))
    if inputs and not report.get("failed"):
        flags.extend(graphic_content(inputs, cues, report, issue))
    return report, flags


def graphic_content(inputs, cues, report, issue):
    """Compare diagrams to other diagrams, without a photo aesthetic model."""
    from services.media import vision

    if not vision.multilingual() or not vision.LOCK.acquire(blocking=False):
        report["semantic_check"] = "unavailable"
        return []
    try:
        shots = [slot["shot"] for slot, _ in inputs]
        candidates = [
            (s["key"], (s["shot"]["start"] + s["shot"]["end"]) / 2, s["narration"]) for s, _ in inputs
        ]
        texts = [item[2] for item in candidates]
        extra, refs = cue_queries(cues, shots)
        frames = [frame for _, group in inputs for frame in group]
        rows = vision.scores(dict(narration=texts + extra), frames)
        n = len(inputs)
        if len(rows) != n + len(extra):
            raise ValueError("Invalid diagram scores")
        matrix = consensus(rows[:n], n)
        relative = center(matrix)
        stats = dict(
            observations={
                key: dict(similarity=round(matrix[i][i], 4)) for i, (key, _, _) in enumerate(candidates)
            }
        )
        flags = score_cues(rows[n:], refs, candidates, stats, issue)
        for i, (key, at, text) in enumerate(candidates):
            other = max(range(n), key=lambda j: relative[j][i])
            if (
                texts[other] != text
                and relative[other][i] - relative[i][i] > 0.035
                and min(rows[other][k] - rows[i][k] for k in range(3 * i, 3 * i + 3)) > 0.065
            ):
                flags.append(dict(issue("graphic_context", at, key), alternative=candidates[other][0]))
        report.update(
            stats,
            semantic_check="scored",
            frames_checked=len(frames),
            caption_frames=sum(x is not None for x in refs),
        )
        return flags
    except (ValueError, TypeError, OSError, subprocess.SubprocessError):
        report["semantic_check"] = "failed"
        return []
    finally:
        vision.LOCK.release()


def consensus(matrix, n):
    if len(matrix) != n or any(len(row) != 3 * n or not all(math.isfinite(x) for x in row) for row in matrix):
        raise ValueError("Invalid score dimensions")
    return [[median(row[i : i + 3]) for i in range(0, n * 3, 3)] for row in matrix]


def center(matrix):
    # Remove each caption's generic affinity for all images in the same edit.
    return [[x - sum(row) / len(row) for x in row] for row in matrix]


def reconsider(flag, slot, slots, frames, baseline):
    """Recheck only ambiguous fragments. A failed recheck preserves the warning."""
    from services.media import vision
    from services.media.context import prompt_for

    if flag.get("confident") or slot.get("number", 1) <= 1:
        return None
    prompt = prompt_for(slot, slots)
    n = len(prompt["hints"] or [])
    if n < 2 or prompt["narration"][0] == slot["narration"] or not vision.LOCK.acquire(blocking=False):
        return None
    try:
        rows = vision.scores(prompt, frames)
        if len(rows) != 2 * n or any(len(row) != 3 or not all(map(math.isfinite, row)) for row in rows):
            return None
        gain = median(rows[0]) - baseline
        # Both contextual narration and visual query must be near the best on every frame.
        if gain >= 0.03 and all(
            max(col) - col[0] <= 0.015 for group in (rows[:n], rows[n:]) for col in zip(*group)
        ):
            return dict(flag, context_gain=round(gain, 4), label="Cần đối chiếu cả câu khi xem cảnh này")
    except (ValueError, TypeError, OSError, subprocess.SubprocessError):
        pass
    finally:
        vision.LOCK.release()
    return None


def audit(folder, slots, issue, compare, *, cues=()):
    from services.media import vision

    report = dict(
        semantic_check="insufficient_queries", frames_checked=0, aesthetic_score=None, observations={}
    )
    findings = []
    media = [s for s in slots if s.get("asset")]
    report["media_total"] = len(media)
    if len(media) > 12:
        media = [media[round(i * (len(media) - 1) / 11)] for i in range(12)]
    if not media:
        return report, findings
    try:
        direct = vision.multilingual()
        groups = []
        shots = []
        candidates = []
        history = []
        for slot in media:
            shot = slot["shot"]
            start, end = shot["start"], shot["end"]
            frames = [frame(folder, at) for at in sample_times(shot)]
            profiles = list(map(portrait, frames))
            key = slot["key"]
            for prev, other in history:
                if sum(similar(a, b) for a, b in zip(profiles, other)) >= 2:
                    findings.append(dict(issue("similar", start, key), alternative=prev))
                    break
            history.append((key, profiles))
            report["observations"][key] = dict(aesthetic=median(p[0] for p in profiles))
            text = slot.get("narration") if direct else (shot.get("asset") or {}).get("query")
            if text and (direct or text.isascii()):
                candidates.append((key, (start + end) / 2, text))
                groups.extend(frames)
                shots.append(shot)
        report["aesthetic_score"] = round(
            sum(x["aesthetic"] for x in report["observations"].values()) / len(media), 1
        )
        if not candidates:
            return report, findings
        if not vision.available() or not vision.LOCK.acquire(blocking=False):
            report["semantic_check"] = "unavailable"
            return report, findings
        try:
            texts = [c[2] for c in candidates]
            extra, refs = cue_queries(cues, shots) if direct else ([], [])
            values, ratings = vision.evaluate(dict(narration=texts + extra) if direct else texts, groups)
            if extra:
                if len(values) != len(texts) + len(extra):
                    raise ValueError("Invalid caption score count")
                cue_rows = values[len(texts) :]
                values = values[: len(texts)]
            if direct:
                from services.media.actions import assess_render

                try:
                    temporal, flags = assess_render(folder, media, frame, vision.scores, issue)
                    if temporal:
                        report["action_order"] = temporal
                        findings.extend(flags)
                except (ValueError, TypeError, OSError, subprocess.SubprocessError):
                    report["action_check_failed"] = True
        finally:
            vision.LOCK.release()
        matrix = consensus(values, len(candidates))
        report.update(
            semantic_check="scored", frames_checked=len(groups), basis="narration" if direct else "query"
        )
        for i, (key, _, _) in enumerate(candidates):
            report["observations"][key]["similarity"] = round(matrix[i][i], 4)
            if ratings:
                report["observations"][key]["laion"] = round(median(ratings[3 * i : 3 * i + 3]), 3)
        if ratings:
            report["laion"] = round(
                sum(report["observations"][k]["laion"] for k, _, _ in candidates) / len(candidates), 3
            )
        if extra:
            findings.extend(score_cues(cue_rows, refs, candidates, report, issue))
            report["caption_frames"] = sum(ref is not None for ref in refs)
        checks = 0
        for flag in compare(candidates, matrix):
            i = next(j for j, c in enumerate(candidates) if c[0] == flag["slot"])
            alt = next(j for j, c in enumerate(candidates) if c[0] == flag["alternative"])
            gaps = [values[alt][k] - values[i][k] for k in range(3 * i, 3 * i + 3)]
            relative = center(matrix)
            if min(gaps) > 0.065 and direct and relative[alt][i] - relative[i][i] > 0.035:
                flag["confident"] = True
            if median(gaps) > 0.055:
                if direct and checks < 3 and not flag.get("confident"):
                    slot = next(s for s in media if s["key"] == flag["slot"])
                    if slot.get("number", 1) > 1:
                        checks += 1
                        note = reconsider(flag, slot, slots, groups[i * 3 : i * 3 + 3], matrix[i][i])
                        if note:
                            report.setdefault("context_notes", []).append(note)
                            continue
                findings.append(flag)
    except (ValueError, TypeError, OSError, subprocess.SubprocessError):
        report.update(semantic_check="failed", frames_checked=0)
    return report, findings
