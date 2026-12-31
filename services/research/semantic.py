"""Suggest existing quote IDs for human comparison. Never certify a claim."""

import math
import subprocess

from services.research.evidence import differences, normalize_percent, signals


def suggest(brief, scorer=None):
    quality = brief["quality"]
    pending = [c for c in quality["claims"] if not c.get("quote_ids") and c["urls"]]
    available = {s["url"]: s["excerpt"] for s in brief["sources"] if s["status"] == "OK"}
    facts = [
        (i, f)
        for i, f in enumerate(brief["facts"], 1)
        if len(f["quote"].strip()) >= 20 and f["quote"] in available.get(f["url"], "")
    ][:24]
    for item in quality["claims"]:
        item.pop("suggested_quote", None)
        item.pop("compare", None)
    quality["semantic_review"] = "NO_CANDIDATES"
    if not pending or not facts:
        return
    claims = pending[:40]
    texts = [c["text"][:500] for c in claims] + [f["quote"][:500] for _, f in facts]
    texts = [normalize_percent(t) for t in texts]
    try:
        if scorer is None:
            from services.media.vision import scores

            scorer = scores
        matrix = scorer(dict(mode="claim_similarity", narration=texts, split=len(claims)), [])
        suggestions = []
        for claim, row in zip(claims, matrix, strict=True):
            candidates = []
            for (number, fact), value in zip(facts, row, strict=True):
                if not math.isfinite(value) or abs(value) > 1.001:
                    raise ValueError("Invalid similarity")
                if fact["url"] in claim["urls"]:
                    candidates.append((value, number, fact["quote"]))
            if candidates:
                candidates.sort(reverse=True)
                best, number, quote = candidates[0]
                if best < 0.85 or (len(candidates) > 1 and best - candidates[1][0] < 0.03):
                    continue
                suggestions.append((claim, number, differences(signals(claim["text"]), signals(quote))))
    except (OSError, ImportError, ValueError, TypeError, subprocess.SubprocessError):
        quality["semantic_review"] = "UNAVAILABLE"
        return
    for claim, number, checks in suggestions:
        claim["suggested_quote"] = number
        claim["compare"] = checks
    quality["semantic_review"] = "LIMITED" if len(pending) > 40 or len(brief["facts"]) > 24 else "RANKED"
