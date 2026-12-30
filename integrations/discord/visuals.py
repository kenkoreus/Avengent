import asyncio
import json
import os
from contextlib import closing
from functools import wraps
from typing import Literal

import aiohttp
import discord

from agents.production import commons as visual
from agents.production.storyboard import media_slots, save, storyboard
from core.exceptions import InvalidAction
from integrations.discord.interactions import authorized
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


def register_visual(bot):
    active = bot.visual_active = set()

    def exclusive(callback):
        @wraps(callback)
        async def scoped(interaction, task_id, *args, **kwargs):
            if not await authorized(interaction):
                return
            key = task_id.upper()
            if key in active:
                raise InvalidAction("Đang xử lý tư liệu cho task này.")
            active.add(key)
            try:
                return await callback(interaction, task_id, *args, **kwargs)
            finally:
                active.discard(key)

        return scoped

    @bot.tree.command(
        name="visual", description="Phân cảnh và chọn ảnh hoặc WebM từ Wikimedia Commons", guild=bot.guild
    )
    @exclusive
    async def command(
        interaction: discord.Interaction,
        task_id: str,
        action: Literal[
            "plan", "search", "select", "preview", "auto", "auto-video", "direct", "generate"
        ] = "generate",
        scene: int = None,
        query: str = None,
        page_id: int = None,
        shot: int = None,
    ):
        if bot.projects is None:
            raise InvalidAction("Chưa cấu hình thư mục dự án.")
        await interaction.response.defer(ephemeral=True)
        if action == "generate":
            await asyncio.to_thread(bot.store.start_visual, task_id.upper())
            await interaction.edit_original_response(content="Đã xếp hàng dựng hình. Xem /status.")
            return
        args = (bot.store, bot.projects, bot.admin, task_id)
        folder, board = await asyncio.to_thread(storyboard, *args)
        rows = board["scenes"]
        if scene is not None and not 1 <= scene <= len(rows):
            raise InvalidAction(f"Chọn cảnh từ 1 đến {len(rows)}.")
        slots = list(media_slots(board))
        if shot is not None and scene is None:
            raise InvalidAction("Chọn scene trước khi chọn shot.")
        targets = [
            s
            for s in slots
            if (scene is None or s["scene"] == scene) and (shot is None or s["number"] == shot)
        ]
        if not targets:
            raise InvalidAction("Không tìm thấy shot. Dùng plan để xem các đoạn hình.")
        auto = action in ("auto", "auto-video", "direct")
        if auto:
            attempts, failures, unmatched, scored, fallback, use_clip = await select_assets(
                folder, slots, targets, action=action, query=query
            )
            current, updated = await asyncio.to_thread(storyboard, *args)
            if current != folder or updated.get("visual_revision") != board.get("visual_revision"):
                raise InvalidAction("Bản hình đã thay đổi. Chạy lại plan.")
            slots = list(media_slots(updated))
        heading = f"{board['task']} · {board['revision']} · {sum(bool(s['asset']) for s in slots)}/{len(slots)} shot có tư liệu"
        if auto:
            heading += f" · {attempts} lượt tìm/tải, {failures} lỗi, {unmatched} cảnh thiếu kết quả khớp từ khóa. Kiểm tra độ phù hợp và giấy phép."
            soft = sum((s["asset"] or {}).get("detail", {}).get("state") == "soft" for s in slots)
            if soft:
                heading += f"\nCần kiểm tra độ nét của {soft} cảnh do thiếu nguồn thay thế."
        if action == "direct":
            provider = os.getenv("STOCK_VIDEO_PROVIDER", "").strip().lower()
            if provider in ("pexels", "pixabay"):
                heading += f"\n{provider.title()} · Kiểm tra tư liệu chờ duyệt trong visuals/assets/stock trước khi dùng."
            heading += (
                f"\nCLIP · {scored} shot được so sánh bằng hình ảnh · {fallback} lần quay về xếp hạng văn bản."
                if use_clip
                else "\nCLIP chưa sẵn sàng. Dùng xếp hạng văn bản."
            )
        if action == "plan" or auto:
            with closing(discord.File(folder / "storyboard.json")) as file:
                await interaction.edit_original_response(content=heading, attachments=[file])
            return
        if scene is None:
            raise InvalidAction("Chọn scene.")
        slot = targets[0]
        results = folder / f"choices-{slot['key']}.json"
        try:
            if action == "search":
                term = (
                    query or slot["shot"].get("asset", {}).get("query") or slot["shot"]["visual"]
                ).strip()[:150]
                if not term:
                    raise InvalidAction("Nhập từ khóa tìm ảnh.")
                choices = (await visual.search(term))[:5]
                await asyncio.to_thread(save, results, choices)
                lines = [heading, f"Cảnh {scene} · Kiểm tra nguồn trước khi chọn page_id."]
                for item in choices:
                    title = discord.utils.escape_markdown(item["title"][:85])
                    lines.append(f"`{item['page_id']}` {title} · {item['license']} · <{item['source']}>")
                if not choices:
                    lines.append("Không có ảnh phù hợp. Thử query ngắn bằng tiếng Anh.")
                await interaction.edit_original_response(content="\n".join(lines))
                return
            asset = slot["asset"]
            if action == "select":
                choices = json.loads(results.read_text(encoding="utf-8")) if results.exists() else []
                selected = next((c for c in choices if c["page_id"] == page_id), None)
                if not selected:
                    raise InvalidAction("Chọn page_id trong kết quả search mới nhất của cảnh.")
                if not asset or asset["image"] != selected["image"] or not (folder / asset["file"]).exists():
                    asset, body = await visual.download(selected)
                    await asyncio.to_thread((folder / asset["file"]).write_bytes, body)
                else:
                    asset = dict(selected, file=asset["file"])
                current, updated = await asyncio.to_thread(storyboard, *args)
                if current != folder or updated.get("visual_revision") != board.get("visual_revision"):
                    raise InvalidAction("Bản thu đã thay đổi. Chạy lại plan.")
                await asyncio.to_thread(save, folder / f"scene-{slot['key']}.json", asset)
                await asyncio.to_thread(storyboard, *args)
        except (aiohttp.ClientError, TimeoutError, ValueError, OSError) as exc:
            raise InvalidAction("Không tải được dữ liệu ảnh. Kiểm tra kết nối hoặc thử ảnh khác.") from exc
        if not asset:
            raise InvalidAction("Cảnh chưa có ảnh. Dùng search rồi select.")
        author = discord.utils.escape_markdown(asset["author"][:250])
        message = (
            f"{board['task']} · {board['revision']} · Cảnh {scene} · {author}\n"
            f"{asset['license']} <{asset['license_url']}> · <{asset['source']}>"
        )
        if asset.get("kind") == "video":
            await interaction.edit_original_response(
                content=message + " · WebM, chỉ dùng hình khi dựng.",
                allowed_mentions=discord.AllowedMentions.none(),
            )
            return
        with closing(discord.File(folder / asset["file"])) as file:
            await interaction.edit_original_response(content=message, attachments=[file])
