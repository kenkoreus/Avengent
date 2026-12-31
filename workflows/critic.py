"""At most two local repair attempts per production revision."""

import hashlib
import json

from agents.production.critic import FIXABLE, better
from agents.production.diagrams import infer
from agents.production.editor import render
from agents.production.storyboard import media_slots, save, storyboard
from core.logging import log
from services.media.library import choose_local


def read(folder, name):
    return json.loads((folder / name).read_text("utf8"))


def eligible(item):
    return (
        item["code"] == "graphic_repeat"
        or item["code"] in FIXABLE
        or (item["code"] == "mismatch" and item.get("confident") is True)
    )


def propose(source, board, issues, excluded=()):
    slots = list(media_slots(board))
    tried = set()
    for item in issues:
        if not eligible(item):
            continue
        for slot in slots:
            if slot["key"] != item["slot"] or slot["pinned"]:
                continue
            old = slot.get("asset") or {}
            if item["code"] == "graphic_repeat":
                shot = slot["shot"]
                if (
                    old
                    or shot.get("motion_span")
                    or shot.get("engine") != "kinetic-1"
                    or (shot.get("asset") or {}).get("strategy") != "graphic"
                ):
                    continue
                # Only use an unambiguous action that the existing visual brief permits.
                action = infer(shot.get("visual") or "") or infer(slot["narration"])
                if not action or action == shot.get("motif") or action in excluded:
                    continue
                if (shot.get("graphic_review") or {}).get("reason") == "review_conflict":
                    continue
                return slot["scene"], slot["number"], dict(graphic_motif=action)
            if old.get("origin") != "library" or not old.get("selection"):
                continue
            if slot["key"] in tried:
                continue
            tried.add(slot["key"])
            target = dict(slot, asset=None)
            if choose_local(source, slots, [target], trial=True, excluded=excluded):
                return slot["scene"], slot["number"], target["asset"]
            if len(tried) >= 3:
                return None


def improve(inputs, folder, stamp, effects, highlight):
    """Keep the published local pointer unchanged unless a trial strictly wins."""
    try:
        audit = read(folder, "critic.json")
        if not any(eligible(i) for i in audit["issues"]):
            return folder
        source, board = storyboard(*inputs)
        if board != read(folder, "storyboard.json"):
            return folder
        base = folder.parent
        initial = dict(id=folder.name, status="pending")
        if read(base, "current.json") != initial or (folder / "repair.json").exists():
            return folder
        old = read(folder, "quality.json")
        attempts = []
        excluded = set()
        best = None
        save(folder / "repair.json", dict(result="started"))
        for _ in range(2):
            if read(base, "current.json") != initial or storyboard(*inputs)[1] != board:
                return folder
            replacement = propose(source, board, audit["issues"], excluded)
            if not replacement:
                break
            scene, shot, asset = replacement
            excluded.add(asset.get("graphic_motif") or asset["file"])
            try:
                trial = render(
                    *inputs, scratch=base, replacement=replacement, effects=effects, highlight=highlight
                )
                updated = read(trial, "critic.json")
                new = read(trial, "quality.json")
                safe = all(count <= old["warnings"].get(key, 0) for key, count in new["warnings"].items())
                for flag in audit["issues"]:
                    if flag["code"] == "mismatch":
                        key = flag["slot"]
                        before = audit["observations"][key]["similarity"]
                        after = updated["observations"].get(key, {}).get("similarity", -1)
                        if not any(i["slot"] == key and i["code"] == "mismatch" for i in updated["issues"]):
                            safe &= after >= before + 0.035
                win = safe and better(audit, updated)
                rank = (
                    -len(updated["issues"]),
                    updated["technical_score"],
                    updated.get("laion") or 0,
                    updated.get("aesthetic_score") or 0,
                )
                attempts.append(
                    dict(
                        trial=trial.name,
                        scene=scene,
                        shot=shot,
                        accepted=win,
                        resolved=sorted(
                            {i["code"] for i in audit["issues"]} - {i["code"] for i in updated["issues"]}
                        ),
                        introduced=sorted(
                            {i["code"] for i in updated["issues"]} - {i["code"] for i in audit["issues"]}
                        ),
                        caption_frames=updated.get("caption_frames", 0),
                        issues=len(updated["issues"]),
                        technical=rank[1],
                        laion=rank[2],
                        aesthetic=rank[3],
                    )
                )
                if win and (not best or rank > best[0]):
                    best = rank, trial
            except Exception as exc:
                log("critic_trial_failed", exc, revision=folder.name)
                attempts.append(dict(result="failed"))
        comparison = dict(original=folder.name, attempts=attempts, before=len(audit["issues"]))
        if not best:
            save(
                folder / "repair.json", dict(comparison, result="retained" if attempts else "no_alternative")
            )
            return folder
        rank, trial = best
        if storyboard(*inputs)[1] != board or read(base, "current.json") != initial:
            return folder
        comparison.update(result="selected", trial=trial.name, after=-rank[0])
        save(trial / "input-board.json", board)
        save(trial / "production.json", dict(id=stamp))
        save(trial / "repair.json", comparison)
        if storyboard(*inputs)[1] != board or read(base, "current.json") != initial:
            return folder
        save(folder / "repair.json", comparison)
        save(
            base / "current.json",
            dict(
                id=trial.name,
                status="pending",
                critic_revision=hashlib.sha256((trial / "storyboard.json").read_bytes()).hexdigest(),
            ),
        )
        return trial
    except Exception as exc:
        log("critic_repair_failed", exc, revision=folder.name)
        return folder
