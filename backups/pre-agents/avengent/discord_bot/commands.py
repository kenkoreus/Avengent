import asyncio
import time

import discord

from avengent.discord_bot.delivery import review_package
from avengent.discord_bot.interactions import attachment_text, authorized, report
from avengent.domain import InvalidAction
from avengent.logging import log
from avengent.research.sources import references as parse_urls


def register(bot):
    @bot.tree.error
    async def command_error(interaction, error):
        await report(interaction, getattr(error, "original", error))

    @bot.tree.command(name="create-video", description="Giao một chủ đề video cho AVENGENT", guild=bot.guild)
    async def create_video(
        interaction: discord.Interaction,
        topic: str,
        instructions: str = "",
        references: str = "",
        attachment: discord.Attachment = None,
        duration: discord.app_commands.Range[int, 1, 15] = 3,
        language: str = "Vietnamese",
    ):
        if not await authorized(interaction):
            return
        await interaction.response.defer()
        options = None
        if bot.settings:
            if (
                not topic.strip()
                or len(topic) > 500
                or len(instructions) > 3000
                or not 1 <= len(language.strip()) <= 40
            ):
                raise InvalidAction("Topic 1–500, instructions ≤3000, language 1–40.")
            options = dict(
                urls=parse_urls(references),
                language=language,
                minutes=duration,
                improvement_rounds=bot.settings.improvement_rounds,
                material=await attachment_text(attachment),
            )
        elif references or attachment or duration != 3 or language != "Vietnamese":
            raise InvalidAction("AI_ENABLED=false")
        task_id = await asyncio.to_thread(
            bot.store.create, bot.admin, topic, instructions, options, interaction.channel_id
        )
        if options:
            await interaction.edit_original_response(
                content=f"📥 **{task_id}** — NEW · Đã xếp hàng. Dùng /status."
            )
            return
        await interaction.edit_original_response(
            content=(
                f"📥 **{task_id}** — {discord.utils.escape_markdown(topic[:180])}\n"
                "Trạng thái: `NEW`\nDùng `/submit-script` để đưa kịch bản vào bước duyệt. Research tự động chưa được kết nối."
            )
        )

    @bot.tree.command(name="status", description="Xem trạng thái công việc", guild=bot.guild)
    async def status(interaction: discord.Interaction, task_id: str):
        if not await authorized(interaction):
            return
        started = time.monotonic()
        try:
            await interaction.response.defer(ephemeral=True)
        except Exception as exc:
            log(
                "status_failed",
                exc,
                stage="ack",
                elapsed_ms=int((time.monotonic() - started) * 1000),
                http_status=getattr(exc, "status", None),
                discord_code=getattr(exc, "code", None),
            )
            raise
        created = getattr(interaction, "created_at", None)
        log(
            "status_ack",
            elapsed_ms=int((time.monotonic() - started) * 1000),
            age_ms=int((time.time() - created.timestamp()) * 1000) if created else None,
        )
        row = await asyncio.to_thread(bot.store.status_snapshot, task_id)
        msg = "Không có task này."
        if row:
            msg = (
                f"**{row['task_id']}** — {discord.utils.escape_markdown(row['topic'][:180])}\n"
                f"Trạng thái: `{row['status']}` | Script v{row['script_version']}"
            )
            if row["phase"]:
                msg += f"\n{row['search'] or 'SEARCH_PENDING'} · {row['reason'] or ''}"
            msg += f"\nEngine · {row['engine']}"
            if row["sync_due"] is not None:
                msg += " · Đang đồng bộ checkpoint"
        try:
            await interaction.edit_original_response(content=msg)
        except Exception as exc:
            log(
                "status_failed",
                exc,
                stage="edit",
                http_status=getattr(exc, "status", None),
                discord_code=getattr(exc, "code", None),
            )
            raise

    if bot.settings:

        @bot.tree.command(
            name="quality", description="Xem báo cáo chất lượng, không gọi Gemini", guild=bot.guild
        )
        async def quality(interaction: discord.Interaction, task_id: str, version: int = None):
            if not await authorized(interaction):
                return
            await interaction.response.defer(ephemeral=True)
            row = await asyncio.to_thread(bot.store.review_copy, task_id, version)
            summary, files = await asyncio.to_thread(
                review_package, row["task_id"], row["version"], row["script"]
            )
            await interaction.edit_original_response(content=summary, attachments=files)

        @bot.tree.command(name="resume", description="Resume a paused AI task", guild=bot.guild)
        async def resume(interaction: discord.Interaction, task_id: str, references: str = ""):
            if not await authorized(interaction):
                return
            await interaction.response.defer(ephemeral=True)
            await asyncio.to_thread(bot.store.resume, task_id.upper(), parse_urls(references))
            await interaction.edit_original_response(content="Đã xếp hàng.")

    @bot.tree.command(name="queue", description="Xem 10 công việc gần nhất", guild=bot.guild)
    async def queue(interaction: discord.Interaction):
        if not await authorized(interaction):
            return
        await interaction.response.defer(ephemeral=True)
        rows = await asyncio.to_thread(bot.store.recent)
        msg = "\n".join(
            f"`{r['task_id']}` `{r['status']}` {discord.utils.escape_markdown(r['topic'][:70])}" for r in rows
        )
        await interaction.edit_original_response(content=msg or "Chưa có task.")

    @bot.tree.command(name="submit-script", description="Đưa kịch bản vào bước duyệt", guild=bot.guild)
    async def submit_script(interaction: discord.Interaction, task_id: str, script: str):
        if not await authorized(interaction):
            return
        await interaction.response.defer(ephemeral=True)
        version = await asyncio.to_thread(
            bot.store.submit, task_id.upper(), bot.admin, script, interaction.channel_id
        )
        await interaction.edit_original_response(
            content=f"Đã lưu v{version}. Bot sẽ gửi yêu cầu duyệt và tự thử lại nếu lỗi."
        )

    @bot.tree.command(
        name="retry-approval", description="Gửi lại yêu cầu duyệt trong kênh này", guild=bot.guild
    )
    async def retry_approval(interaction: discord.Interaction, task_id: str):
        if not await authorized(interaction):
            return
        await interaction.response.defer(ephemeral=True)
        await asyncio.to_thread(bot.store.retry, task_id.upper(), bot.admin, interaction.channel_id)
        await interaction.edit_original_response(content="Đã xếp hàng gửi lại yêu cầu duyệt.")
