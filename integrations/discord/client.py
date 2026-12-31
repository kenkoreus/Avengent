import asyncio
import importlib
import time

import discord
from discord.ext import commands

from core.logging import log
from infrastructure.repositories import Store
from infrastructure.worker import sync_one
from integrations.discord.approvals import ApprovalView
from integrations.discord.commands import register
from integrations.discord.delivery import deliver_one, review_package
from integrations.discord.voice_approval import VoiceApprovalView
from integrations.discord.voice_worker import VoiceWorker
from services.memory.notes import purge


class AgentBot(commands.Bot):
    def __init__(self, guild_id, admin, path, settings=None, engine="langgraph", *, projects=None):
        super().__init__(
            command_prefix="!",
            intents=discord.Intents.default(),
            allowed_mentions=discord.AllowedMentions.none(),
        )
        self.guild = discord.Object(id=guild_id)
        self.admin = admin
        self.projects = projects
        self.store = Store(path, engine=engine)
        self.worker = None
        self.settings = settings
        self.external_worker = False
        self.processor = None
        self.shutdown = asyncio.Event()
        self.voice_worker = VoiceWorker(self.store, projects, self) if projects is not None else None
        register(self)

    async def setup_hook(self):
        rows = await asyncio.to_thread(self.store.setup)
        await asyncio.to_thread(self.store.bind_production)
        if self.store.engine == "langgraph" or await asyncio.to_thread(self.store.has_graph_tasks):
            # Import before connecting to the gateway, never on the first interaction.
            await asyncio.to_thread(importlib.import_module, "core.graph")
        for task_id, version in rows:
            self.add_view(ApprovalView(task_id, version))
        for task_id, version in await asyncio.to_thread(self.store.voice_views):
            self.add_view(VoiceApprovalView(task_id, version))
        await self.tree.sync(guild=self.guild)
        self.worker = asyncio.create_task(self.dispatch_outbox())
        if self.voice_worker:
            from integrations.discord.dashboard import restore, watch
            from workflows.assisted import ProductionContext, run_worker

            await restore(self)
            self.dash_task = asyncio.create_task(watch(self))
            if not self.external_worker:
                context = ProductionContext(
                    self.store, self.projects, self.admin, self.render_lock, self.visual_active
                )
                from workflows.catalog import sync_loop

                self.catalog_task = asyncio.create_task(sync_loop(self.store, self.projects, self.shutdown))
                self.production_task = asyncio.create_task(run_worker(context, self.shutdown, self.is_ready))
            self.processor_voice = asyncio.create_task(
                self.voice_worker.run(delivery_only=self.external_worker)
            )
        else:
            self.processor_voice = None
        if self.settings:
            self.processor = asyncio.create_task(self.processing_loop())

    async def processing_loop(self):
        from workflows.registry import content_step

        step = None if self.external_worker else content_step(self.store, self.settings)
        while not self.shutdown.is_set():
            try:
                if self.is_ready():
                    await self.send_pause_notice()
                    if step and await step():
                        continue
            except Exception as exc:
                log("processing_failed", exc)
            await asyncio.sleep(2)

    async def send_pause_notice(self):
        row = await asyncio.to_thread(self.store.notice)
        if row:
            channel = self.get_partial_messageable(row["channel"])
            await channel.send(
                f"⏸ **{row['task_id']}** · RESEARCH_INSUFFICIENT\n"
                "Chưa đủ nguồn. Dùng /resume với references để cung cấp URL công khai.",
                allowed_mentions=discord.AllowedMentions.none(),
            )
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
            return await channel.send(
                summary,
                view=ApprovalView(task_id, version),
                files=files,
                allowed_mentions=discord.AllowedMentions.none(),
            )
        return await channel.send(
            f"📝 **{task_id} — Script v{version}**\n{job['script']}",
            view=ApprovalView(task_id, version),
            allowed_mentions=discord.AllowedMentions.none(),
        )

    async def dispatch_outbox(self):
        cleanup_at = 0
        while not self.shutdown.is_set():
            try:
                if time.monotonic() >= cleanup_at:
                    cleanup_at = time.monotonic() + 3600
                    await asyncio.to_thread(purge, self.store)
                if (
                    self.is_ready()
                    and not self.external_worker
                    and not self.settings
                    and await sync_one(self.store)
                ):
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
        if getattr(self, "processor_voice", None):
            self.processor_voice.cancel()
            await asyncio.gather(self.processor_voice, return_exceptions=True)
        for name in ("dash_task", "production_task", "catalog_task"):
            if task := getattr(self, name, None):
                await asyncio.gather(task, return_exceptions=True)
        await super().close()
        log("shutdown")
