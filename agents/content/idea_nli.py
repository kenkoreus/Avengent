"""Experimental pair reranker. Test offline before enabling for the worker."""

from itertools import combinations
from math import isfinite

from agents.content.idea_review import candidates


def rerank(quality, scorer=None):
    if scorer is None:
        from services.media.vision import scores

        scorer = scores
    items = list(candidates(quality["claims"]))[:48]
    kept = [p for p in quality.get("idea_pairs", []) if p.get("method") != "semantic"]
    seen = {tuple(p["scenes"]) for p in kept}
    if len(items) < 2:
        return
    matrix = scorer(dict(mode="idea_similarity", narration=[item[2] for item in items]), [])
    shortlist = []
    for (i, a), (j, b) in combinations(enumerate(items), 2):
        if a[1] == b[1] or (a[1], b[1]) in seen or a[4][2] != b[4][2]:
            continue
        if a[4][1] and b[4][1] and a[4][1] != b[4][1]:
            continue
        if matrix[i][j] >= 0.35:
            shortlist.append((matrix[i][j], i, j))
    results = []
    if shortlist:
        shortlist = sorted(shortlist, reverse=True)[:48]
        pairs = [(items[x][2], items[y][2]) for _, i, j in shortlist for x, y in ((i, j), (j, i))]
        probs = scorer(dict(mode="idea_similarity", encoder="nli", pairs=pairs), [])
        if len(probs) != len(pairs) or any(
            len(row) != 3 or not all(isfinite(v) and 0 <= v <= 1 for v in row) for row in probs
        ):
            raise ValueError("Invalid probabilities")
        for n, (sim, i, j) in enumerate(shortlist):
            a, b = probs[2 * n : 2 * n + 2]
            entail = (a[0] + b[0]) / 2
            contradiction = max(a[2], b[2])
            if contradiction > 0.4 or entail < 0.15:
                continue
            if items[i][4][0] != items[j][4][0] and min(a[0], b[0]) < 0.25:
                continue
            # A nearly identical sentence frame can mask a changed object.
            # Require stronger entailment when most vocabulary is shared.
            left, right = items[i][3], items[j][3]
            overlap = len(left & right) / len(left | right)
            penalty = max(0.0, overlap - 0.25) * (1 - min(a[0], b[0]))
            results.append((entail + 0.35 * sim - 0.25 * contradiction - penalty, i, j))
    used = set()
    for value, i, j in sorted(results, reverse=True):
        if len(kept) >= 8 or value < 0.40:
            break
        a, b = items[i], items[j]
        if i in used or j in used or (a[1], b[1]) in seen:
            continue
        kept.append(dict(first=a[0], second=b[0], scenes=[a[1], b[1]], method="semantic"))
        used.update((i, j))
        seen.add((a[1], b[1]))
    quality.update(idea_pairs=kept, idea_review="CHECKED")
