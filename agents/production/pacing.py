"""Locate quiet passages in local narration without a speech recognition model."""

import audioop
import wave
from bisect import bisect_left


def pauses(path):
    if not path.is_file():
        return []
    result = []
    with wave.open(str(path), "rb") as src:
        rate = src.getframerate()
        if src.getsampwidth() != 2 or src.getnchannels() != 1 or rate < 1000:
            return []
        start = None
        step = rate // 50
        # 20 ms windows. Ignore leading/trailing padding and sustained silence.
        for i in range(min(src.getnframes() // step, 7200 * rate // step)):
            data = src.readframes(step)
            if audioop.rms(data, 2) < 180:
                if start is None:
                    start = i
            elif start is not None:
                if start and 5 <= i - start <= 50:
                    result.append(round((start + i) * step / (2 * rate), 4))
                start = None
    return result


def cuts(start, end, excerpts, quiet):
    """Fit estimated phrase boundaries to pauses while reserving time for later shots."""
    weights = [max(1, len(text.split())) for text in excerpts]
    total = sum(weights)
    elapsed = 0
    points = [(start, "scene")]
    for i, weight in enumerate(weights[:-1], 1):
        elapsed += weight
        remaining = len(weights) - i
        lo = max(points[-1][0] + 3, end - 6 * remaining)
        hi = min(points[-1][0] + 6, end - 3 * remaining)
        target = min(hi, max(lo, start + (end - start) * elapsed / total))
        # Sentence endings can land on slightly later pauses than mid-clause cuts.
        tolerance = 0.85 if excerpts[i - 1].rstrip().endswith((".", "?", "!", "…")) else 0.65
        idx = bisect_left(quiet, target)
        candidates = [
            t for t in quiet[max(0, idx - 1) : idx + 1] if lo <= t <= hi and abs(t - target) <= tolerance
        ]
        if candidates:
            points.append((min(candidates, key=lambda t: abs(t - target)), "pause"))
        else:
            points.append((target, "phrase"))
    return [*points, (end, "scene")]
