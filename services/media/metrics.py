"""Offline measurements from frame differences and FFmpeg blur metadata."""

import math
import re
from statistics import median

from core.exceptions import InvalidAction


def motion_stats(deltas, fps):
    """Frame-to-frame mean luma differences, excluding the first frame."""
    if not deltas or fps <= 0:
        raise InvalidAction("Không đo được chuyển động.")
    values = deltas[1:]
    run = longest = still = 0
    for value in values:
        if value < 0.04:
            run += 1
            still += 1
            longest = max(longest, run)
        else:
            run = 0
    ordered = sorted(values) or [0]
    return dict(
        frames=len(deltas),
        near_static_pairs=still,
        longest_static_ms=round(1000 * longest / fps),
        p99_luma_delta=round(ordered[int(0.99 * len(ordered))], 3),
        max_luma_delta=round(ordered[-1], 3),
    )


def blur_summary(data):
    # FFmpeg edge width in pixels. Low-detail artwork may have no measurable edges.
    values = []
    for raw in re.findall(rb"lavfi.blur=([^\s]+)", data):
        try:
            value = float(raw)
        except ValueError:
            continue
        if math.isfinite(value) and value > 0:
            values.append(value)
    return dict(
        samples=len(values),
        median_edge_px=round(median(values), 2) if values else None,
        soft_samples=sum(value >= 9 for value in values),
    )


def cadence_events(deltas, fps, start, end):
    """Detect clustered holds and motion impulses inside a shot, never across cuts."""
    if fps < 12 or end - start < 1:
        return
    guard = max(2, round(0.18 * fps))
    first = max(1, round(start * fps) + guard)
    last = min(len(deltas), round(end * fps) - guard)
    runs = []
    impulses = []
    radius = max(3, round(fps / 6))
    pos = first + 1
    while pos < last - 1:
        value = deltas[pos]
        if value < 0.04:
            left = pos
            while pos < last and deltas[pos] < 0.04:
                pos += 1
            length = pos - left
            if pos < last and 2 <= length <= 0.25 * fps and min(deltas[left - 1], deltas[pos]) >= 0.45:
                runs.append((left, length))
            continue
        if 4 <= value < 35 and first + radius <= pos < last - radius:
            around = deltas[pos - radius : pos] + deltas[pos + 1 : pos + radius + 1]
            baseline = median(around)
            if (
                baseline >= 0.25
                and value > 5 * baseline
                and max(deltas[pos - 1], deltas[pos + 1]) < 2 * baseline
            ):
                impulses.append((pos, 1))
        pos += 1
    for code, events in (("stutter", runs), ("motion_pulse", impulses)):
        # One notice per cluster. Isolated pauses and individual accents are intentional often enough.
        i = 0
        while i + 2 < len(events):
            if events[i + 2][0] - events[i][0] > 1.5 * fps:
                i += 1
                continue
            j = i + 3
            while j < len(events) and events[j][0] - events[j - 1][0] <= 0.75 * fps:
                j += 1
            yield dict(
                code=code, at=events[i][0] / fps, until=round(sum(events[j - 1]) / fps, 3), events=j - i
            )
            i = j
