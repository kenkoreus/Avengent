"""Bounded editorial passes on unpublished initial drafts only."""

import json

from agents.content.critic import RATE
from services.editorial import revision_plan

TARGET = 80
MAX_ROUNDS = 2
PHASE = "SCRIPT_IMPROVING"

# Every pass is a schema-restricted patch to the best validated draft.
FIXES = {
    "style": (
        "scenes",
        "Replace formulaic or repeated narration with a concrete step in the same example. Preserve evidence and caveats.",
    ),
    "duration": ("scenes", "Match target spoken length with useful examples, not filler."),
    "timeline": ("scenes", "Budget the hook separately. Match scene seconds to the target."),
    "pacing": ("scenes", "Rebalance speech across scenes at the supplied reading rate."),
    "visual": ("scenes", "Provide distinct framing, action and labels separated by | every 10-15 seconds."),
    "hook": ("hook", "Shorten the opening to one concrete question under 10 seconds."),
    "metadata": ("tags", "Remove irrelevant years, preserving historically relevant dates."),
    "language": ("", "Use the requested language for all speech. Translate source meaning naturally."),
    "source": ("scenes facts", "Cite only relevant exact evidence. Remove unsupported claims."),
    "claim": (
        "scenes facts needs_verification",
        "Check conflicting evidence, negations, trends, numeric and absolute claims. Qualify or remove unsupported ones.",
    ),
    "diversity": ("scenes facts", "Use additional independent evidence only if relevant and available."),
    "open": (
        "scenes facts needs_verification",
        "Resolve issues with evidence or remove the unsupported claim. Keep unresolved items listed.",
    ),
}


def revision_job(job):
    brief = json.loads(job["script"])
    report = brief["quality"]

    def language_sections(code, issues):
        if code != "language":
            return ()
        return ("scenes" if issue["scene"] else "hook" for issue in issues if issue["code"] == code)

    fields, instructions = revision_plan(report, FIXES, extra_sections=language_sections)
    feedback = dict(
        sections=fields,
        feedback=instructions,
        round=job["round"],
        previous_score=report["score"],
        target_score=TARGET,
        spoken_units=report["units"],
        desired_units=job["options"]["minutes"] * RATE,
        issues=report["issues"][:32],
        preserve="Keep supported statements, prior caveats and the topic. Never hide warnings for points.",
    )
    repeats = [pair["scenes"] for pair in report.get("idea_pairs", []) if pair.get("method") != "semantic"]
    if "scenes" in fields and repeats:
        feedback["possible_repeats"] = repeats
        instructions.append(
            "Check possible_repeats (1-based scene pairs). Advance the example if redundant. Keep purposeful callbacks, differences and warnings."
        )
    return dict(job, feedback=feedback)
