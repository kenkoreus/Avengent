"""AVENGENT manual script review. No network activity on import."""
import asyncio
import io
import json
import logging
import os
import time
from pathlib import Path

import discord
from discord.ext import commands
from dotenv import load_dotenv

from storage import Store, InvalidAction
from generation import Settings, Gemini, FIELDS
from quality import enrich, markdown, timestamp
from pipeline import process, sync_one
from research import Wikipedia, attachment_text, references as parse_urls


def log(event, error=None, **fields):
    if error:
        fields["error_type"] = type(error).__name__
    logging.log(logging.ERROR if error else logging.INFO, json.dumps({"event": event, **fields}))


def config(env):
    def snowflake(key):
        value = env.get(key, "").strip()
        if not (value.isascii() and value.isdigit() and len(value) <= 19 and 0 < int(value) < 2**63):
            raise ValueError(key)
        return int(value)

    token = env.get("DISCORD_BOT_TOKEN", "").strip()
    if not token or token == "put_your_token_here" or any(c.isspace() for c in token):
        raise ValueError("DISCORD_BOT_TOKEN")
    path = env.get("DATABASE_PATH", "avengent.sqlite3").strip()
    if not path or path == ":memory:" or Path(path).is_dir() or not Path(path).parent.is_dir():
        raise ValueError("DATABASE_PATH")
    return token, snowflake("DISCORD_GUILD_ID"), snowflake("DISCORD_ADMIN_ID"), Path(path)


async def report(interaction, error):
    if isinstance(error, InvalidAction):
        msg = str(error)
    else:
        log("interaction_failed", error)
        msg = "Có lỗi khi xử lý. Kiểm tra /status trước khi thử lại."
    try:
        if interaction.response.is_done():
            await interaction.followup.send(msg, ephemeral=True)
        else:
            await interaction.response.send_message(msg, ephemeral=True)
    except Exception as exc:
        log("error_response_failed", exc)


async def authorized(interaction):
    bot = interaction.client
    if interaction.user.id == bot.admin and interaction.guild_id == bot.guild.id:
        return True
    await interaction.response.send_message("Lệnh này chỉ dành cho Admin.", ephemeral=True)
    return False


class Revision(discord.ui.Modal, title="Revise script"):
    sections = discord.ui.TextInput(label="Sections (comma separated)", max_length=200,
                                    placeholder="hook, scenes, facts")
    feedback = discord.ui.TextInput(label="Feedback", style=discord.TextStyle.paragraph, max_length=1200)

    def __init__(self, view):
        super().__init__(timeout=600)
        self.review = view

    async def on_submit(self, interaction):
        if not await authorized(interaction):
            return
        keys = list(dict.fromkeys(k.strip() for k in self.sections.value.split(",")))
        if not set(keys) <= FIELDS.keys() or not self.feedback.value.strip():
            raise InvalidAction("Sections: " + ", ".join(FIELDS))
        await self.review.decide(interaction, "revise", dict(sections=keys, feedback=self.feedback.value))

    async def on_error(self, interaction, error):
        await report(interaction, error)


class ApprovalView(discord.ui.View):
    def __init__(self, task_id, version):
        super().__init__(timeout=None)
        self.task_id, self.version = task_id, version
        for label, style in [("Approve", discord.ButtonStyle.success),
                             ("Revise", discord.ButtonStyle.secondary),
                             ("Reject", discord.ButtonStyle.danger)]:
            action = label.lower()
            button = discord.ui.Button(label=label, style=style,
                                       custom_id=f"avengent:{action}:{task_id}:{version}")
            button.callback = self.callback_for(action)
            self.add_item(button)

    def callback_for(self, action):
        async def perform(interaction):
            if not await authorized(interaction):
                return
            if action == "revise" and interaction.client.settings and await asyncio.to_thread(
                    interaction.client.store.job_info, self.task_id):
                await interaction.response.send_modal(Revision(self))
                return
            await self.decide(interaction, action)
        return perform

    async def decide(self, interaction, action, feedback=None):
        await interaction.response.defer()
        settings = interaction.client.settings
        limits = (settings.maximum, settings.daily) if settings and feedback else None
        status = await asyncio.to_thread(interaction.client.store.decide, self.task_id,
                                         self.version, interaction.user.id, action, feedback, limits)
        for item in self.children:
            item.disabled = True
        try:
            await interaction.edit_original_response(view=self)
        except Exception as exc:
            log("disable_failed", exc, task=self.task_id)
        self.stop()
        msg = f"✅ {self.task_id}: {status}."
        if action == "approve":
            msg += " Chưa có video nào được sản xuất/upload."
        await interaction.followup.send(msg)

    async def on_error(self, interaction, error, item):
        await report(interaction, error)


async def deliver_one(store, send):
    job = await asyncio.to_thread(store.claim)
    if not job:
        return False
    try:
        async with asyncio.timeout(60):
            message = await send(job)
    except Exception as exc:
        log("approval_send_failed", exc, task=job["task_id"], attempt=job["attempts"] + 1)
        message = None
    await asyncio.to_thread(store.finish, job, message.id if message else None)
    return True


def review_package(task_id, version, script):
    try:
        brief = json.loads(script)
        if not isinstance(brief, dict) or not all(k in brief for k in FIELDS):
            raise ValueError
        if "quality" not in brief or "storyboard" not in brief:
            brief = enrich(brief)
        doc = markdown(brief, task_id, version)
    except (ValueError, KeyError, TypeError, IndexError) as exc:
        raise InvalidAction("Chỉ hỗ trợ kịch bản JSON do AVENGENT tạo.") from exc
    q = brief["quality"]
    notes = list(dict.fromkeys(item["code"] for item in q["issues"]))
    summary = (f"**{task_id} — Script v{version}** · {q['status']} · {q['score']}/100\n"
               f"Mục tiêu {timestamp(q['target_seconds'])} · Đọc khoảng {timestamp(q['spoken_seconds'])} "
               f"· Dựng {timestamp(q['planned_seconds'])}\n"
               f"{brief['evidence']} · {brief['search']} · {q['cited_hosts']} tên miền\n"
               f"{brief['titles'][0][:200]}\n{brief['hook'][:350]}\n"
               "Đọc báo cáo Markdown và kiểm chứng lời thoại trước khi duyệt.")
    if notes:
        summary += "\nCần kiểm tra · " + ", ".join(notes)
    if "improvement" in brief:
        history = brief["improvement"]
        scores = " → ".join(str(n) for n in history["scores"])
        summary += (f"\nĐiểm từng bản nháp · {scores} · {history['reason']}"
                    f"\nChọn vòng {history['selected_round']} (0 là bản đầu tiên).")
    base = f"{task_id}-v{version}"
    files = [discord.File(io.BytesIO(script.encode()), filename=base+".json"),
             discord.File(io.BytesIO(doc.encode()), filename=base+".md")]
    return summary, files


class AgentBot(commands.Bot):
    def __init__(self, guild_id, admin, path, settings=None, engine="legacy"):
        super().__init__(command_prefix="!", intents=discord.Intents.default(),
                         allowed_mentions=discord.AllowedMentions.none())
        self.guild = discord.Object(id=guild_id)
        self.admin = admin
        self.store = Store(path, engine=engine)
        self.worker = None
        self.settings = settings
        self.processor = None
        self.shutdown = asyncio.Event()
        register(self)

    async def setup_hook(self):
        rows = await asyncio.to_thread(self.store.setup)
        if self.store.engine == "langgraph" or await asyncio.to_thread(self.store.has_graph_tasks):
            # Import before connecting to the gateway, never on the first interaction.
            import importlib
            await asyncio.to_thread(importlib.import_module, "workflow")
        for task_id, version in rows:
            self.add_view(ApprovalView(task_id, version))
        await self.tree.sync(guild=self.guild)
        self.worker = asyncio.create_task(self.dispatch_outbox())
        if self.settings:
            self.processor = asyncio.create_task(self.processing_loop())

    async def processing_loop(self):
        provider = Gemini(self.settings)
        search = Wikipedia() if self.settings.search else None
        while not self.shutdown.is_set():
            try:
                if self.is_ready():
                    await self.send_pause_notice()
                    if await process(self.store, self.settings, provider, search):
                        continue
            except Exception as exc:
                log("processing_failed", exc)
            await asyncio.sleep(2)

    async def send_pause_notice(self):
        row = await asyncio.to_thread(self.store.notice)
        if row:
            channel = self.get_partial_messageable(row["channel"])
            await channel.send(f"⏸ **{row['task_id']}** · RESEARCH_INSUFFICIENT\n"
                               "Chưa đủ nguồn. Dùng /resume với references để cung cấp URL công khai.",
                               allowed_mentions=discord.AllowedMentions.none())
            await asyncio.to_thread(self.store.notified, row["id"])

    async def on_ready(self):
        log("ready")

    async def on_disconnect(self):
        log("gateway_disconnected")

    async def on_resumed(self):
        log("gateway_resumed")

    async def send_approval(self, job):
        channel = self.get_partial_messageable(job["channel_id"])
        task_id, version = job["task_id"], job["version"]
        if job.get("generated"):
            summary, files = await asyncio.to_thread(review_package, task_id, version, job["script"])
            return await channel.send(summary, view=ApprovalView(task_id, version),
                                      files=files,
                                      allowed_mentions=discord.AllowedMentions.none())
        return await channel.send(f"📝 **{task_id} — Script v{version}**\n{job['script']}",
                                  view=ApprovalView(task_id, version),
                                  allowed_mentions=discord.AllowedMentions.none())

    async def dispatch_outbox(self):
        while not self.shutdown.is_set():
            try:
                if self.is_ready() and not self.settings and await sync_one(self.store):
                    continue
                if self.is_ready() and await deliver_one(self.store, self.send_approval):
                    continue
            except Exception as exc:
                log("outbox_failed", exc)
            deadline = time.monotonic() + 2
            try:
                await asyncio.wait_for(self.shutdown.wait(), 2)
            except TimeoutError:
                lag = time.monotonic() - deadline
                if lag >= 0.5:
                    log("event_loop_delay", lag_ms=int(lag * 1000))

    async def close(self):
        self.shutdown.set()
        if self.processor:
            await asyncio.gather(self.processor, return_exceptions=True)
        if self.worker:
            await asyncio.wait([self.worker], timeout=10)
            if not self.worker.done():
                self.worker.cancel()
            await asyncio.gather(self.worker, return_exceptions=True)
        await super().close()
        log("shutdown")


def register(bot):
    @bot.tree.error
    async def command_error(interaction, error):
        await report(interaction, getattr(error, "original", error))

    @bot.tree.command(name="create-video", description="Giao một chủ đề video cho AVENGENT", guild=bot.guild)
    async def create_video(interaction: discord.Interaction, topic: str, instructions: str = "",
                           references: str = "", attachment: discord.Attachment = None,
                           duration: discord.app_commands.Range[int, 1, 15] = 3, language: str = "Vietnamese"):
        if not await authorized(interaction):
            return
        await interaction.response.defer()
        options = None
        if bot.settings:
            if not topic.strip() or len(topic) > 500 or len(instructions) > 3000 or not 1 <= len(language.strip()) <= 40:
                raise InvalidAction("Topic 1–500, instructions ≤3000, language 1–40.")
            options = dict(urls=parse_urls(references), language=language, minutes=duration,
                           improvement_rounds=bot.settings.improvement_rounds,
                           material=await attachment_text(attachment))
        elif references or attachment or duration != 3 or language != "Vietnamese":
            raise InvalidAction("AI_ENABLED=false")
        task_id = await asyncio.to_thread(bot.store.create, bot.admin, topic, instructions, options, interaction.channel_id)
        if options:
            await interaction.edit_original_response(content=f"📥 **{task_id}** — NEW · Đã xếp hàng. Dùng /status.")
            return
        await interaction.edit_original_response(content=(
            f"📥 **{task_id}** — {discord.utils.escape_markdown(topic[:180])}\n"
            "Trạng thái: `NEW`\nDùng `/submit-script` để đưa kịch bản vào bước duyệt. Research tự động chưa được kết nối."))

    @bot.tree.command(name="status", description="Xem trạng thái công việc", guild=bot.guild)
    async def status(interaction: discord.Interaction, task_id: str):
        if not await authorized(interaction):
            return
        started = time.monotonic()
        try:
            await interaction.response.defer(ephemeral=True)
        except Exception as exc:
            log("status_failed", exc, stage="ack", elapsed_ms=int((time.monotonic()-started)*1000),
                http_status=getattr(exc, "status", None), discord_code=getattr(exc, "code", None))
            raise
        created = getattr(interaction, "created_at", None)
        log("status_ack", elapsed_ms=int((time.monotonic()-started)*1000),
            age_ms=int((time.time()-created.timestamp())*1000) if created else None)
        row = await asyncio.to_thread(bot.store.status_snapshot, task_id)
        msg = "Không có task này."
        if row:
            msg = (f"**{row['task_id']}** — {discord.utils.escape_markdown(row['topic'][:180])}\n"
                   f"Trạng thái: `{row['status']}` | Script v{row['script_version']}")
            if row["phase"]:
                msg += f"\n{row['search'] or 'SEARCH_PENDING'} · {row['reason'] or ''}"
            msg += f"\nEngine · {row['engine']}"
            if row["sync_due"] is not None:
                msg += " · Đang đồng bộ checkpoint"
        try:
            await interaction.edit_original_response(content=msg)
        except Exception as exc:
            log("status_failed", exc, stage="edit", http_status=getattr(exc, "status", None),
                discord_code=getattr(exc, "code", None))
            raise

    if bot.settings:
        @bot.tree.command(name="quality", description="Xem báo cáo chất lượng, không gọi Gemini", guild=bot.guild)
        async def quality(interaction: discord.Interaction, task_id: str, version: int = None):
            if not await authorized(interaction):
                return
            await interaction.response.defer(ephemeral=True)
            row = await asyncio.to_thread(bot.store.review_copy, task_id, version)
            summary, files = await asyncio.to_thread(review_package, row["task_id"], row["version"], row["script"])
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
        msg = "\n".join(f"`{r['task_id']}` `{r['status']}` {discord.utils.escape_markdown(r['topic'][:70])}"
                        for r in rows)
        await interaction.edit_original_response(content=msg or "Chưa có task.")

    @bot.tree.command(name="submit-script", description="Đưa kịch bản vào bước duyệt", guild=bot.guild)
    async def submit_script(interaction: discord.Interaction, task_id: str, script: str):
        if not await authorized(interaction):
            return
        await interaction.response.defer(ephemeral=True)
        version = await asyncio.to_thread(bot.store.submit, task_id.upper(), bot.admin, script, interaction.channel_id)
        await interaction.edit_original_response(content=f"Đã lưu v{version}. Bot sẽ gửi yêu cầu duyệt và tự thử lại nếu lỗi.")

    @bot.tree.command(name="retry-approval", description="Gửi lại yêu cầu duyệt trong kênh này", guild=bot.guild)
    async def retry_approval(interaction: discord.Interaction, task_id: str):
        if not await authorized(interaction):
            return
        await interaction.response.defer(ephemeral=True)
        await asyncio.to_thread(bot.store.retry, task_id.upper(), bot.admin, interaction.channel_id)
        await interaction.edit_original_response(content="Đã xếp hàng gửi lại yêu cầu duyệt.")


def main():
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    # Avoid third-party exception text and request URLs in console output.
    for name in ("discord", "dotenv", "asyncio", "aiohttp"):
        logger = logging.getLogger(name)
        logger.propagate = False
        logger.addHandler(logging.NullHandler())
    try:
        load_dotenv()
        token, guild, admin, path = config(os.environ)
        engine = os.getenv("WORKFLOW_ENGINE", "legacy").strip().lower()
        AgentBot(guild, admin, path, Settings.read(os.environ), engine).run(token, log_handler=None)
    except Exception as exc:
        log("startup_or_runtime_failed", exc)
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
