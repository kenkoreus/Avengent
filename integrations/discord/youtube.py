import asyncio
from contextlib import ExitStack
from typing import Literal

import discord

from agents.growth.publisher import publish, status, verify
from agents.growth.seo import prepare
from agents.production.review import review
from core.exceptions import InvalidAction
from integrations.discord.interactions import authorized


def register_youtube(bot):
    @bot.tree.command(
        name="youtube", description="Chuẩn bị và xác nhận từng bước đăng YouTube", guild=bot.guild
    )
    async def youtube(
        interaction: discord.Interaction,
        task_id: str,
        action: Literal["prepare", "upload", "thumbnail", "schedule", "public", "status", "verify"],
        confirm: str = None,
        kids: bool = None,
        when: str = None,
    ):
        if not await authorized(interaction):
            return
        await interaction.response.defer(ephemeral=True)
        key = task_id.upper()
        if action == "verify":
            row = await asyncio.to_thread(verify, bot.store, bot.admin, key)
        elif action == "status":
            row = await asyncio.to_thread(status, bot.store, key)
        else:
            args = bot.store, bot.projects, bot.admin, key
            folder, decision = await asyncio.to_thread(review, args, "preview", None, None)
            if decision != "approved":
                raise InvalidAction("Duyệt bản dựng bằng /video trước.")
            if action == "prepare":
                task = await asyncio.to_thread(bot.store.get, key)
                await asyncio.to_thread(prepare, task, folder)
                await asyncio.to_thread(bot.store.queue_catalog, key)
                with ExitStack() as stack:
                    files = [discord.File(folder / name) for name in ("thumbnail.jpg", "youtube.json")]
                    for file in files:
                        stack.callback(file.close)
                    await interaction.edit_original_response(
                        content=f"{key} · Kiểm tra nội dung và kênh trước khi tải riêng tư. "
                        f"Xác nhận `PRIVATE-{folder.name}` và chọn kids.",
                        attachments=files,
                    )
                return
            row = await asyncio.to_thread(
                publish, bot.store, bot.admin, key, folder, action, confirm, kids, when
            )
        text = (
            f"{key} · {row['revision']} · {row['state']} · ID {row['video_id'] or '—'} "
            f"{row['publish_at'] or ''}"
            if row
            else "Chưa có yêu cầu tải lên."
        )
        await interaction.edit_original_response(content=text)
