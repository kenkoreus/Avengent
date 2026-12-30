"""Measure relative narration retrieval on six local rendered scenes."""

import json
import sys
from pathlib import Path

from agents.production.perception import center, consensus, frame
from services.media import vision


def measure(folder):
    scenes = json.loads((folder / "storyboard.json").read_text("utf8"))["scenes"]
    if len(scenes) != 6 or not vision.multilingual():
        raise ValueError("Requires six scenes and local multilingual weights")
    frames = [
        frame(folder, row["start"] + p * (row["end"] - row["start"]))
        for row in scenes
        for p in (0.22, 0.5, 0.78)
    ]
    texts = [row["text"] for row in scenes]
    descriptions = [". ".join(s["visual"] for s in row["shots"]) for row in scenes]
    raw = vision.scores(dict(narration=texts + descriptions), frames)
    values = consensus(raw[:6], 6)
    contextual = center(
        consensus(
            [[0.65 * a + 0.35 * b for a, b in zip(first, second)] for first, second in zip(raw[:6], raw[6:])],
            6,
        )
    )
    context_rank = [1 + sum(row[i] > contextual[i][i] for row in contextual) for i in range(6)]
    ranks = [1 + sum(row[i] > values[i][i] for row in values) for i in range(6)]
    relative = center(values)
    adjusted = [1 + sum(row[i] > relative[i][i] for row in relative) for i in range(6)]
    print(
        json.dumps(
            dict(
                centered_rank=adjusted,
                context_rank=context_rank,
                revision=folder.name,
                frames=len(frames),
                rank=ranks,
                top1=ranks.count(1),
                top3=sum(r <= 3 for r in ranks),
                scores=[[round(s, 4) for s in row] for row in values],
            ),
            indent=2,
        )
    )


if __name__ == "__main__":
    measure(Path(sys.argv[1]))
