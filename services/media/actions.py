"""Relative evidence of two ordered actions. No topic-specific labels."""

import math
import re
from statistics import mean

ORDER = re.compile(r"\b(?:rồi(?:\s+đến)?|sau\s+đó|tiếp\s+theo|kế\s+đến|then|afterwards)\b", re.I)


def phases(text):
    parts = [s.strip(" \n.,:;!?") for s in ORDER.split(text or "")]
    if len(parts) == 2 and all(len(s.split()) >= 2 for s in parts):
        return parts
    return None


def evidence(first, last):
    if (
        len(first) != len(last)
        or len(first) < 3
        or not all(math.isfinite(v) for row in (first, last) for v in row)
    ):
        raise ValueError("Invalid temporal scores")
    gap = [a - b for a, b in zip(first, last)]
    k = max(1, len(gap) // 3)
    change = mean(gap[:k]) - mean(gap[-k:])
    if change <= -0.025 and mean(gap[:k]) < 0 and mean(gap[-k:]) > 0:
        state = "reverse"
    elif change >= 0.025 and mean(gap[:k]) > 0 and mean(gap[-k:]) < 0:
        state = "consistent"
    else:
        state = "uncertain"
    return dict(state=state, change=round(change, 4), samples=len(gap))


def assess_render(folder, media, frame, score, issue):
    results = {}
    flags = []
    for slot in media:
        if not isinstance(slot.get("asset"), dict) or slot["asset"].get("kind") != "video":
            continue
        pair = phases(slot.get("narration"))
        if not pair:
            continue
        shot = slot["shot"]
        start, end = shot["start"], shot["end"]
        frames = [frame(folder, start + (end - start) * t) for t in (0.14, 0.26, 0.38, 0.5, 0.62, 0.74, 0.86)]
        first, last = score(dict(narration=pair), frames)
        result = evidence(first, last)
        results[slot["key"]] = result
        if result["state"] != "consistent":
            flags.append(issue("order_" + result["state"], (start + end) / 2, slot["key"]))
        if len(results) >= 3:
            break
    return results, flags
