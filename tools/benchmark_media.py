"""Rank local footage by narration alone and with the planned search term."""

import json
import sys
from pathlib import Path

from agents.production.perception import frame
from agents.production.storyboard import media_slots
from services.media import vision


def measure(folder):
    board = json.loads((folder / "storyboard.json").read_text("utf8"))
    slots = [
        s
        for s in media_slots(board)
        if s.get("asset") and s.get("narration") and (s["shot"].get("asset") or {}).get("query")
    ][:12]
    n = len(slots)
    if n < 2:
        raise ValueError("Requires two or more media slots")
    frames = [
        frame(folder, s["start"] + (s["end"] - s["start"]) * p)
        for slot in slots
        for s in [slot["shot"]]
        for p in (0.22, 0.5, 0.78)
    ]
    terms = [s["shot"]["asset"]["query"] for s in slots]
    rows = vision.scores(dict(narration=[s["narration"] for s in slots], hints=terms), frames)
    from services.media.context import contrast, prompt_for

    prompts = [prompt_for(s, slots) for s in slots]
    if not all(p["hints"] and len(p["hints"]) == n for p in prompts):
        raise ValueError("Comparison requires distinct ASCII hints and up to six slots")
    contexts = vision.scores(dict(narration=[p["narration"][0] for p in prompts], hints=terms), frames)
    for weight in (0, 0.35, "context"):
        ranks = []
        for i in range(n):
            if weight == "context":
                indices = [terms.index(t) for t in prompts[i]["hints"]]
                values, _ = contrast([contexts[k + j] for k in (0, n) for j in indices], n)
            else:
                values = [(1 - weight) * x + weight * y for x, y in zip(rows[i], rows[i + n], strict=True)]
            scores = [
                0.7 * sum(values[j : j + 3]) / 3 + 0.3 * min(values[j : j + 3])
                for j in range(0, len(values), 3)
            ]
            ranks.append(1 + sum(x > scores[i] for x in scores))
        print(dict(hint_weight=weight, ranks=ranks, top1=ranks.count(1)))


if __name__ == "__main__":
    measure(Path(sys.argv[1]))
