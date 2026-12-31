"""Advisory retrieval for low lexical overlap. Never change approval or scores."""

import math
import re
import subprocess
from itertools import combinations

from agents.content.story import RECAP
from services.research.evidence import signals


def candidates(claims):
    for number, claim in enumerate(claims[:160], 1):
        text = claim["text"].strip().casefold()
        words = re.findall(r"\w+", text)
        if not 6 <= len(words) <= 50 or len(text) > 350 or text.endswith("?") or RECAP.match(text):
            continue
        yield number, claim["scene"], claim["text"].strip(), set(words), signals(text)


def review_ideas(quality, scorer=None):
    kept = [pair for pair in quality.get("idea_pairs", []) if pair.get("method") != "semantic"]
    quality["idea_pairs"] = kept
    quality["idea_review"] = "SKIPPED"
    if len(kept) >= 8:
        return
    items = list(candidates(quality["claims"]))
    # Round-robin across scenes so the ending remains represented.
    counts = {}

    def position(item):
        scene = item[1]
        counts[scene] = counts.get(scene, 0) + 1
        return counts[scene]

    batch = sorted(sorted(items, key=position)[:48])
    seen = {tuple(pair["scenes"]) for pair in kept}
    eligible = []
    strict = set()
    for (i, a), (j, b) in combinations(enumerate(batch), 2):
        if a[1] == b[1] or (a[1], b[1]) in seen:
            continue
        neg, direction, numbers = a[4]
        other_neg, other_direction, other_numbers = b[4]
        if neg != other_neg or numbers != other_numbers:
            continue
        if direction and other_direction and direction != other_direction:
            continue
        overlap = len(a[3] & b[3]) / len(a[3] | b[3])
        if overlap > 0.35:
            continue
        if overlap > 0.20 or direction != other_direction:
            strict.add((i, j))
        eligible.append((i, j))
    if not eligible:
        return
    try:
        if scorer is None:
            from services.media.vision import scores

            scorer = scores
        matrix = scorer(dict(mode="idea_similarity", narration=[item[2] for item in batch]), [])
        if len(matrix) != len(batch) or any(
            len(row) != len(batch) or any(not math.isfinite(v) or abs(v) > 1.001 for v in row)
            for row in matrix
        ):
            raise ValueError("Invalid idea matrix")
        ranked = sorted(
            ((matrix[i][j], i, j) for i, j in eligible if (i, j) not in strict or matrix[i][j] >= 0.78),
            reverse=True,
        )
    except (OSError, ValueError, TypeError, ImportError, subprocess.SubprocessError):
        quality["idea_review"] = "UNAVAILABLE"
        return
    quality["idea_review"] = "LIMITED" if len(items) > 48 or len(quality["claims"]) > 160 else "CHECKED"
    # Keep only a mutually strongest eligible match for each sentence.
    nearest = {}
    for _, i, j in ranked:
        nearest.setdefault(i, j)
        nearest.setdefault(j, i)
    for similarity, i, j in ranked:
        if similarity < 0.55 or len(kept) >= 8:
            break
        if nearest[i] != j or nearest[j] != i:
            continue
        # Weak matches need real competing sentences, including those filtered
        # out for contradictory markers. A lone pair has no margin evidence.
        if similarity < 0.65:
            alternatives = [
                matrix[k][n]
                for k in (i, j)
                for n in range(len(batch))
                if n not in (i, j) and batch[n][1] != batch[k][1]
            ]
            if not alternatives or similarity - max(alternatives) < 0.10:
                continue
        a, b = batch[i], batch[j]
        scenes = (a[1], b[1])
        if scenes not in seen:
            kept.append(dict(first=a[0], second=b[0], scenes=list(scenes), method="semantic"))
            seen.add(scenes)
