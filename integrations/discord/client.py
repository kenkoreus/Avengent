import asyncio
import importlib
import time

import discord
from discord.ext import commands

from core.logging import log
from infrastructure.repositories import Store
from infrastructure.worker import process, sync_one
from integrations.discord.approvals import ApprovalView
from integrations.discord.commands import register
from integrations.discord.delivery import deliver_one, review_package
from services.llm.gemini import Gemini
from services.memory.notes import purge
from services.research.sources import Crossref, Wikipedia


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
        self.processor = None
        self.shutdown = asyncio.Event()
        register(self)

    async def setup_hook(self):
        rows = await asyncio.to_thread(self.store.setup)
        if self.store.engine == "langgraph" or await asyncio.to_thread(self.store.has_graph_tasks):
            # Import before connecting to the gateway, never on the first interaction.
            await asyncio.to_thread(importlib.import_module, "core.graph")
        for task_id, version in rows:
            self.add_view(ApprovalView(task_id, version))
        await self.tree.sync(guild=self.guild)
        self.worker = asyncio.create_task(self.dispatch_outbox())
        if self.settings:
            self.processor = asyncio.create_task(self.processing_loop())

    async def processing_loop(self):
        provider = Gemini(self.settings)
        search = tuple(
            engine
            for enabled, engine in [(self.settings.search, Wikipedia()), (self.settings.crossref, Crossref())]
            if enabled
        )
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
