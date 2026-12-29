import asyncio
import json
from contextlib import closing
from typing import Literal

import aiohttp
import discord

from agents.production import visual
from agents.production.storyboard import save, storyboard
from core.exceptions import InvalidAction
from integrations.discord.interactions import authorized


def register_visual(bot):
    @bot.tree.command(name="visual", description="Phân cảnh và chọn ảnh Wikimedia Commons", guild=bot.guild)
    async def command(interaction: discord.Interaction, task_id: str,
                      action: Literal["plan", "search", "select", "preview", "auto"],
                      scene: int = None, query: str = None, page_id: int = None):
        if not await authorized(interaction):
            return
        if bot.projects is None:
            raise InvalidAction("Chưa cấu hình thư mục dự án.")
        await interaction.response.defer(ephemeral=True)
        args = (bot.store, bot.projects, bot.admin, task_id)
        folder, board = await asyncio.to_thread(storyboard, *args)
        rows = board["scenes"]
        if action == "auto":
            used = {r["asset"]["page_id"] for r in rows if r["asset"]}
            files = {r["asset"]["file"] for r in rows if r["asset"]}
            for row in rows:
                if row["asset"]:
                    continue
                term = (query or row["shots"][0]["visual"]).strip()[:150]
                try:
                    for item in await visual.search(term):
                        if item["page_id"] in used:
                            continue
                        choice, body = await visual.download(item)
                        if choice["file"] in files:
                            continue
                        path = folder / f"scene-{row['scene']}.json"
                        if path.exists():
                            break
                        await asyncio.to_thread((folder / choice["file"]).write_bytes, body)
                        save(path, choice)
                        used.add(choice["page_id"])
                        files.add(choice["file"])
                        break
                except (InvalidAction, aiohttp.ClientError, ValueError, OSError):
                    continue
            current, board = await asyncio.to_thread(storyboard, *args)
            if current != folder:
                raise InvalidAction("Bản thu đã thay đổi. Chạy lại plan.")
            rows = board["scenes"]
        heading = f"{board['task']} · {board['revision']} · {sum(bool(r['asset']) for r in rows)}/{len(rows)} cảnh có ảnh"
        if action in ("plan", "auto"):
            with closing(discord.File(folder / "storyboard.json")) as file:
                await interaction.edit_original_response(content=heading, attachments=[file])
            return
        if scene is None or not 1 <= scene <= len(rows):
            raise InvalidAction(f"Chọn cảnh từ 1 đến {len(rows)}.")
        row = rows[scene - 1]
        results = folder / f"choices-{scene}.json"
        try:
            if action == "search":
                term = (query or row["shots"][0]["visual"]).strip()[:150]
                if not term:
                    raise InvalidAction("Nhập từ khóa tìm ảnh.")
                choices = await visual.search(term)
                await asyncio.to_thread(save, results, choices)
                lines = [heading, f"Cảnh {scene} · Kiểm tra nguồn trước khi chọn page_id."]
                for item in choices:
                    title = discord.utils.escape_markdown(item["title"][:85])
                    lines.append(f"`{item['page_id']}` {title} · {item['license']} · <{item['source']}>")
                if not choices:
                    lines.append("Không có ảnh phù hợp. Thử query ngắn bằng tiếng Anh.")
                await interaction.edit_original_response(content="\n".join(lines))
                return
            asset = row["asset"]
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
                current, _ = await asyncio.to_thread(storyboard, *args)
                if current != folder:
                    raise InvalidAction("Bản thu đã thay đổi. Chạy lại plan.")
                await asyncio.to_thread(save, folder / f"scene-{scene}.json", asset)
                await asyncio.to_thread(storyboard, *args)
        except (aiohttp.ClientError, TimeoutError, ValueError, OSError) as exc:
            raise InvalidAction("Không tải được dữ liệu ảnh. Kiểm tra kết nối hoặc thử ảnh khác.") from exc
        if not asset:
            raise InvalidAction("Cảnh chưa có ảnh. Dùng search rồi select.")
        author = discord.utils.escape_markdown(asset["author"][:250])
        message = (f"{board['task']} · {board['revision']} · Cảnh {scene} · {author}\n"
                   f"{asset['license']} <{asset['license_url']}> · <{asset['source']}>")
        with closing(discord.File(folder / asset["file"])) as file:
            await interaction.edit_original_response(content=message, attachments=[file])
