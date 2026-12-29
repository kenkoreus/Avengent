"""Bounded editorial passes on unpublished initial drafts only."""

import json

from agents.content.critic import RATE

TARGET = 80
MAX_ROUNDS = 2
PHASE = "SCRIPT_IMPROVING"

# Every pass is a schema-restricted patch to the best validated draft.
FIXES = {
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
    fields = set()
    instructions = []
    for code in report["deductions"]:
        names, guidance = FIXES[code]
        fields.update(names.split())
        if code == "language":
            fields.update(
                "scenes" if issue["scene"] else "hook" for issue in report["issues"] if issue["code"] == code
            )
        instructions.append(guidance)
    feedback = dict(
        sections=sorted(fields),
        feedback=instructions,
        round=job["round"],
        previous_score=report["score"],
        target_score=TARGET,
        spoken_units=report["units"],
        desired_units=job["options"]["minutes"] * RATE,
        issues=report["issues"][:32],
        preserve="Keep supported statements, prior caveats and the topic. Never hide warnings for points.",
    )
    return dict(job, feedback=feedback)
