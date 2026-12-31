import asyncio
import os

import aiohttp

from agents.production import commons as visual
from agents.production.storyboard import save
from core.exceptions import InvalidAction
from services.media import vision


async def select_assets(folder, slots, targets, *, action="direct", query=None):
    if action == "direct" and not query:
        from services.media.library import choose_local, spread

        await asyncio.to_thread(choose_local, folder, slots, targets)
        targets = spread(targets)
        provider = os.getenv("STOCK_VIDEO_PROVIDER", "").strip().lower()
        if (
            provider in ("pexels", "pixabay")
            and sum((s.get("asset") or {}).get("kind") == "video" for s in slots) < 3
        ):
            from core.logging import log
            from services.media.stock import discover

            for target in targets:
                intent = target["shot"].get("asset") or {}
                if (
                    target.get("asset")
                    or target.get("pinned")
                    or intent.get("strategy") != "video"
                    or not intent.get("query")
                ):
                    continue
                status = await discover(folder.parents[1] / "assets", provider, intent["query"])
                log("stock_video", provider=provider, status=status)
                if status != "existing":
                    break
    used = {s["asset"]["page_id"] for s in slots if s["asset"]}
    files = {s["asset"]["file"] for s in slots if s["asset"]}
    videos = sum((s["asset"] or {}).get("kind") == "video" for s in slots)
    failures = unmatched = attempts = scored = fallback = 0
    use_clip = action == "direct" and await asyncio.to_thread(vision.available)
    cache = {}
    for slot in targets:
        if attempts >= 8:
            break
        if slot["asset"] or (action == "direct" and slot.get("pinned")):
            continue
        design = slot["shot"]
        intent = design.get("asset", {})
        strategy = intent.get("strategy", "licensed_or_graphic")
        if action == "direct" and strategy == "graphic":
            continue
        video = action == "auto-video" or (action == "direct" and strategy == "video")
        if video and videos >= 3:
            if action == "auto-video":
                continue
            video = False
        term = (query or intent.get("query") or design["visual"]).strip()[:150]
        if not term or (action == "direct" and not query and not intent.get("query")):
            continue
        # Only the approved public search term leaves the process.
        context = " ".join((design["visual"], design.get("excerpt", "")))
        motion = action == "direct" and strategy == "video"
        path = folder / f"scene-{slot['key']}.json"
        for lookup_video in (True, False) if motion and video else (video,):
            if attempts >= 10 or path.exists():
                break
            try:
                if (term, lookup_video) not in cache:
                    attempts += 1
                    cache[term, lookup_video] = (
                        await visual.search(term, video=True) if lookup_video else await visual.search(term)
                    )
                matches = visual.rank_choices(cache[term, lookup_video], term, context=context, action=motion)
                candidates = []
                pool = set()
                duration = design["end"] - design["start"]
                weak = []
                limit = 3 if use_clip and term.isascii() else 1
                group_end = min(10, attempts + 3)
                for item in matches:
                    if attempts >= group_end or len(candidates) >= limit:
                        break
                    if item["page_id"] in used:
                        continue
                    attempts += 1
                    try:
                        choice, body = await visual.download(item)
                    except (InvalidAction, aiohttp.ClientError, ValueError, OSError, TimeoutError):
                        failures += 1
                        continue
                    if choice["file"] in files or choice["file"] in pool:
                        continue
                    pool.add(choice["file"])
                    detail = await asyncio.to_thread(
                        vision.inspect_source, body, choice.get("kind") == "video", duration
                    )
                    choice = dict(choice, detail=detail)
                    if lookup_video and (detail.get("motion") is False or detail["state"] == "abrupt"):
                        continue
                    if detail["state"] == "soft":
                        weak.append((choice, body))
                        continue
                    candidates.append((choice, body))
                if not candidates and weak:
                    candidates.append(max(weak, key=lambda pair: pair[0]["detail"]["edge_score"]))
                if not candidates:
                    continue
                if len(candidates) > 1:
                    (choice, body), result = await asyncio.to_thread(
                        vision.choose, candidates, term, duration
                    )
                    scored += int(result == "scored")
                    fallback += int(result != "scored")
                else:
                    choice, body = candidates[0]
                if path.exists():
                    break
                await asyncio.to_thread((folder / choice["file"]).write_bytes, body)
                await asyncio.to_thread(save, path, choice)
                used.add(choice["page_id"])
                files.add(choice["file"])
                videos += int(lookup_video)
            except (InvalidAction, aiohttp.ClientError, ValueError, OSError, TimeoutError):
                failures += 1
            if path.exists():
                break
        if not path.exists():
            unmatched += 1
    return attempts, failures, unmatched, scored, fallback, use_clip
