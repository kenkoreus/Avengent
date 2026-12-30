"""Compare candidate footage to nearby shots, without sending text off device."""

import math
from statistics import mean


def prompt_for(slot, slots):
    def query(s):
        return ((s["shot"].get("asset") or {}).get("query") or "").strip()

    def spoken(s):
        text = s["narration"]
        if s.get("number", 1) > 1 and s.get("scene") is not None:
            prev = next(
                (p for p in slots if p.get("scene") == s.get("scene") and p.get("number") == s["number"] - 1),
                None,
            )
            if prev and prev.get("narration"):
                # Resolve references such as “those wheels” without swallowing the current shot.
                return " ".join(prev["narration"].split()[-12:]) + " " + text
        return text

    term = query(slot)
    if not term or not term.isascii():
        return dict(narration=[spoken(slot)], hints=None)
    hints = [term]
    texts = [spoken(slot)]
    for other in sorted(slots, key=lambda x: abs(x["shot"]["start"] - slot["shot"]["start"])):
        q = query(other)
        if (
            other.get("key") == slot.get("key")
            or not other.get("narration")
            or not q
            or not q.isascii()
            or q.casefold() in {h.casefold() for h in hints}
            or (other["shot"].get("asset") or {}).get("strategy") == "graphic"
        ):
            continue
        hints.append(q)
        texts.append(spoken(other))
        if len(hints) == 6:
            break
    return dict(narration=texts, hints=hints)


def contrast(rows, count):
    """Discount frames scoring highly for every shot. Require both channels to reject."""
    if (
        len(rows) != count * 2
        or not rows[0]
        or any(len(row) != len(rows[0]) or not all(map(math.isfinite, row)) for row in rows)
    ):
        raise ValueError("Bad contextual scores")
    scores = []
    conflicts = []
    for column in zip(*rows):
        narration = column[:count]
        hints = column[count:]
        fused = [0.65 * a + 0.35 * b for a, b in zip(narration, hints)]
        scores.append(fused[0] - (0.65 * mean(fused[1:]) if count > 1 else 0))
        conflicts.append(
            {
                i
                for i in range(1, count)
                if narration[i] - narration[0] > 0.055 and hints[i] - hints[0] > 0.055
            }
        )
    return scores, conflicts
