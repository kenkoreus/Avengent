"""Compare one exported human review per render against its actual critic report."""

import argparse
import json
from collections import Counter
from pathlib import Path


def compare(folder, ballot):
    report = json.loads((folder / "critic.json").read_text("utf8"))
    board = json.loads((folder / "storyboard.json").read_text("utf-8-sig"))
    if report["revision"] != folder.name or ballot["revision"] != folder.name:
        raise ValueError("Wrong revision")

    def tally(rows, expected, allowed):
        counts = Counter()
        for row, ref in zip(rows, expected, strict=True):
            if any(row[key] != value for key, value in ref.items()) or row["vote"] not in allowed:
                raise ValueError("Invalid review")
            counts[row["vote"] or "unrated"] += 1
        return dict(counts)

    scenes = [dict(scene=i, at=r["start"]) for i, r in enumerate(board["scenes"], 1)]
    flags = [{k: x[k] for k in ("at", "code", "slot")} for x in report["issues"]]
    return dict(
        revision=folder.name,
        scenes=tally(ballot["scenes"], scenes, (None, "ok", "missed", "flagged", "unsure")),
        warnings=tally(ballot["votes"], flags, (None, "agree", "disagree", "unsure")),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("votes", type=Path)
    args = parser.parse_args()
    print(json.dumps(compare(args.folder, json.loads(args.votes.read_text("utf-8-sig")))))
