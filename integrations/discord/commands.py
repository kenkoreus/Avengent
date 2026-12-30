import asyncio
import time
from typing import Literal

import discord

from agents.growth.analytics import analytics
from agents.production.recording import voice as recording
from core.exceptions import InvalidAction
from core.logging import log
from infrastructure.projects import prepare_project
from integrations.discord.delivery import review_package
from integrations.discord.interactions import attachment_text, authorized, report
from integrations.discord.video import register_video
from integrations.discord.visuals import register_visual
from integrations.discord.youtube import register_youtube
from services.memory.notes import lesson_option, lookup, manage
from services.research.sources import references as parse_urls
from services.tts.engine import get_audio_duration


def register(bot):
    register_visual(bot)
    register_video(bot)
    register_youtube(bot)

    @bot.tree.command(name="analytics", description="Hiệu suất YouTube và đề xuất chủ đề", guild=bot.guild)
    @discord.app_commands.describe(
        days="Số ngày trong kỳ, mặc định 28",
        until="Ngày cuối kỳ YYYY-MM-DD theo giờ Thái Bình Dương",
        views="Lượt xem",
        minutes="Tổng số phút xem",
        retention="Phần trăm video được xem trung bình",
        ctr="CTR hình thu nhỏ từ Studio, ví dụ 4.5 cho 4,5%",
        confirm="Mã từ suggest để lưu vào bộ nhớ",
    )
    async def performance(
        interaction: discord.Interaction,
        action: Literal["sync", "record", "report", "compare", "suggest", "approve"],
        task_id: str = "",
        days: int = 28,
        until: str = None,
        views: int = None,
        minutes: float = None,
        retention: float = None,
        ctr: float = None,
        confirm: str = None,
    ):
        if not await authorized(interaction):
            return
        await interaction.response.defer(ephemeral=True)
        text = await asyncio.to_thread(
            analytics,
            bot.store,
            bot.guild.id,
            bot.admin,
            action,
            task_id,
            days,
            until,
            views,
            minutes,
            retention,
            ctr,
            confirm,
        )
        await interaction.edit_original_response(
            content=text, allowed_mentions=discord.AllowedMentions.none()
        )

    @bot.tree.command(
        name="memory", description="Ghi chú nội bộ · PROFILE, STYLE hoặc mã task đã duyệt", guild=bot.guild
    )
    async def memory(
        interaction: discord.Interaction,
        action: Literal["search", "view", "save", "delete"],
        key: str = "",
        note: str = "",
        days: discord.app_commands.Range[int, 1, 90] = 30,
    ):
        if not await authorized(interaction):
            return
        await interaction.response.defer(ephemeral=True)
        result = await asyncio.to_thread(manage, bot.store, bot.guild.id, bot.admin, action, key, note, days)
        await interaction.edit_original_response(
            content=discord.utils.escape_markdown(result)[:1900],
            allowed_mentions=discord.AllowedMentions.none(),
        )

    def quota_text(snapshot):
        reset = snapshot["reset"]
        text = (
            f"Hạn mức nội bộ AVENGENT · Đã dùng {snapshot['used']}/{bot.settings.daily} lượt\n"
            f"Nội bộ: Còn {snapshot['internal_remaining']} · Google: Còn {snapshot['google_remaining']}\n"
            f"Làm mới <t:{reset}:F> (<t:{reset}:R>)"
        )
        text += (
            f"\n60 giây · RPM {snapshot['rpm']}/{bot.settings.rpm} · TPM dự trù {snapshot['tpm']}/{bot.settings.tpm}"
            "\nNgày theo giờ Pacific. Xem quota thực tế của Google trong AI Studio."
        )
        if snapshot["task"] is not None:
            text += f"\nTask · {snapshot['task']}/{bot.settings.maximum} lượt trong toàn bộ vòng đời"
        return text

    @bot.tree.error
    async def command_error(interaction, error):
        await report(interaction, getattr(error, "original", error))

    @bot.tree.command(name="create-video", description="Giao một chủ đề video cho AVENGENT", guild=bot.guild)
    @discord.app_commands.describe(
        public_visuals="Cho phép gửi từ khóa hình ảnh của kịch bản tới Commons. Mặc định chỉ dùng hình cục bộ.",
        mode="Assisted tự dựng sau khi duyệt kịch bản. Manual giữ từng bước duyệt.",
        learn_from="Mã task có gợi ý Analytics đã duyệt. Chỉ gửi gợi ý biên tập cho Gemini.",
        use_memory="Gửi PROFILE và STYLE hiện hành cho Gemini khi viết và sửa. Mặc định tắt.",
    )
    async def create_video(
        interaction: discord.Interaction,
        topic: str,
        instructions: str = "",
        references: str = "",
        attachment: discord.Attachment = None,
        duration: discord.app_commands.Range[int, 1, 15] = 3,
        language: str = "Vietnamese",
        use_memory: bool = False,
        learn_from: str = "",
        mode: Literal["assisted", "manual"] = "assisted",
        public_visuals: bool = False,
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
            if use_memory:
                options["memory_guild"] = bot.guild.id
            if learn_from:
                options["lesson"] = await asyncio.to_thread(
                    lesson_option, bot.store, bot.guild.id, bot.admin, learn_from
                )
        elif (
            use_memory or learn_from or references or attachment or duration != 3 or language != "Vietnamese"
        ):
            raise InvalidAction("AI_ENABLED=false")
        task_id = await asyncio.to_thread(
            bot.store.create,
            bot.admin,
            topic,
            instructions,
            options,
            interaction.channel_id,
            assisted=mode == "assisted" and bot.projects is not None,
            public_visuals=public_visuals,
        )
        try:
            if bot.projects is not None:
                await asyncio.to_thread(prepare_project, bot.projects, task_id)
        except (OSError, ValueError) as exc:
            # The task is already committed. Never suggest submitting it twice.
            log("project_directory_failed", exc, task=task_id)
        try:
            previous = await asyncio.to_thread(
                lookup, bot.store, bot.guild.id, bot.admin, topic, duplicate=True
            )
            if previous:
                await interaction.followup.send(
                    "Chủ đề trùng với ghi chú đã duyệt: "
                    + ", ".join(r["key"] for r in previous)
                    + ". Task mới vẫn được giữ.",
                    ephemeral=True,
                )
        except Exception as exc:
            log("memory_lookup_failed", exc, task=task_id)
        if mode == "assisted" and bot.projects is not None:
            from integrations.discord.dashboard import initial

            await initial(bot, interaction, task_id)
            return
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
            if bot.projects is not None:
                from infrastructure.assisted import get_run

                run = await asyncio.to_thread(get_run, bot.store, task_id.upper())
                if run:
                    msg += f"\nAssisted · {run['stage']} · {run['error'] or ''}" + (
                        " · PAUSED" if run["paused"] else ""
                    )
                audio = await asyncio.to_thread(bot.store.voice_status, task_id.upper())
                if audio:
                    msg += chr(10) + voice_text(audio)
                visual_row = await asyncio.to_thread(bot.store.visual_status, task_id.upper())
                if visual_row:
                    msg += chr(10) + "Hình · " + visual_row["state"]
                    if visual_row["state"] == "VISUAL_FAILED":
                        msg += (
                            " · " + visual_row["error"] + " · kiểm tra ảnh và licenses.json rồi dùng /visual"
                        )
            if row["reason"] == "DAILY_LIMIT" and bot.settings:
                snapshot = await asyncio.to_thread(bot.store.quota, bot.settings, row["task_id"])
                msg += (
                    "\n" + quota_text(snapshot) + "\nBot tự tiếp tục sau khi đổi ngày Pacific nếu còn lượt."
                )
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

        @bot.tree.command(name="quota", description="Hạn mức nội bộ và thời điểm làm mới", guild=bot.guild)
        async def quota(interaction: discord.Interaction, task_id: str = ""):
            if not await authorized(interaction):
                return
            await interaction.response.defer(ephemeral=True)
            snapshot = await asyncio.to_thread(bot.store.quota, bot.settings, task_id.strip().upper())
            await interaction.edit_original_response(content=quota_text(snapshot))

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

    @bot.tree.command(
        name="voice", description="Tạo audio từ script đã duyệt hoặc thử lại khi lỗi", guild=bot.guild
    )
    async def voice(
        interaction: discord.Interaction,
        task_id: str,
        action: Literal["generate", "preview", "redo", "approve"] = None,
        scene: int = None,
        revision: str = None,
        part: int = None,
    ):
        if not await authorized(interaction):
            return
        if bot.projects is None:
            raise InvalidAction("Chưa cấu hình thư mục dự án.")
        await interaction.response.defer(ephemeral=True)
        if action is not None:
            if action == "generate" and scene is not None:
                raise InvalidAction("Dùng redo để đọc lại một cảnh.")
            folder, approved = await asyncio.to_thread(
                recording, bot.store, bot.projects, bot.admin, task_id, action, scene, revision
            )
            audio = folder / (f"{scene}.wav" if scene else "voice.wav")
            duration = await asyncio.to_thread(get_audio_duration, audio)
            label = f"Cảnh {scene}" if scene else "Toàn bài"
            state = "Đã duyệt" if approved else "Chờ duyệt"
            message = (
                f"{task_id.upper()} · {folder.parent.name} · {state} · {label} {duration:.2f}s"
                f"\nrevision: `{folder.name}`"
            )
            files = []
            try:
                if action != "approve":
                    if audio.stat().st_size <= interaction.guild.filesize_limit:
                        files.append(discord.File(audio))
                    else:
                        message += (
                            "\nFile quá lớn. Dùng preview theo cảnh hoặc nghe file trong thư mục audio."
                        )
                    files.append(discord.File(folder / "timeline.json"))
                await interaction.edit_original_response(content=message, attachments=files)
            finally:
                for file in files:
                    file.close()

            return
        if part is not None:
            from integrations.discord.voice_worker import package

            row = await asyncio.to_thread(bot.store.voice_status, task_id.upper())
            if not row or not row["seconds"]:
                raise InvalidAction("Chưa có audio.")
            message, files = await asyncio.to_thread(package, bot.projects, row, part)
            try:
                await interaction.edit_original_response(content=message, attachments=files)
            finally:
                for file in files:
                    file.close()
            return
        await asyncio.to_thread(bot.store.start_voice, task_id.upper(), bot.admin, interaction.channel_id)
        await interaction.edit_original_response(content="Đã xếp hàng tạo audio.")

    if bot.projects is not None:

        @bot.tree.command(name="audio-status", description="Xem tiến độ giọng đọc", guild=bot.guild)
        async def audio_status(interaction: discord.Interaction, task_id: str):
            if not await authorized(interaction):
                return
            await interaction.response.defer(ephemeral=True)
            row = await asyncio.to_thread(bot.store.voice_status, task_id.upper())
            await interaction.edit_original_response(content=voice_text(row))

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


def voice_text(row):
    if not row:
        return "Chưa có audio."
    text = f"Audio v{row['version']} · {row['state']} · {row['done']}/{row['total']} đoạn · {row['seconds'] or 0:.1f}s"
    if row["error"]:
        text += (
            " · "
            + row["error"]
            + (" · dùng /voice để thử lại" if row["state"] == "VOICE_FAILED" else " · đang thử gửi lại")
        )
    return text
