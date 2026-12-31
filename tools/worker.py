"""Run durable jobs without a Discord client. One producer per SQLite database."""

import argparse
import asyncio
import json
import logging
import os
import signal
from pathlib import Path

from dotenv import dotenv_values

from agents.production.artifacts import AGENT_ID
from core.config import ENV_FILE, Settings, channel_scope, database_path, snowflake, worker_mode
from core.logging import log
from core.runtime import production_lock
from infrastructure.repositories import Store
from infrastructure.storage import project_root
from workflows.assisted import ProductionContext
from workflows.registry import catalog, registry


def configure(env, projects: Path):
    settings = Settings.read(env)
    store = Store(database_path(env), env.get("WORKFLOW_ENGINE", "langgraph").strip().lower())
    store.scope = channel_scope(env)
    context = ProductionContext(store, projects, snowflake(env, "DISCORD_ADMIN_ID"))
    return context, registry(context, settings)


async def serve(worker, once, context):
    from workflows.catalog import sync_loop, sync_one

    if once:
        step = await worker.tick()
        if await asyncio.to_thread(sync_one, context.store, context.projects) and not step:
            step = "catalog"
        log("worker_once", agent=worker.agent.agent_id, step=step or "idle")
        return
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    previous = {}

    def request_stop(*_):
        loop.call_soon_threadsafe(stop.set)

    try:
        for sig in (signal.SIGINT, signal.SIGTERM):
            previous[sig] = signal.signal(sig, request_stop)
        catalog_task = asyncio.create_task(sync_loop(context.store, context.projects, stop))
        try:
            await worker.run(stop)
        finally:
            stop.set()
            await catalog_task
    finally:
        for sig, handler in previous.items():
            signal.signal(sig, handler)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("list", "check", "run", "once"))
    parser.add_argument("--agent", default=AGENT_ID)
    args = parser.parse_args()
    logging.basicConfig(level=logging.WARNING, format="%(message)s")
    logging.getLogger().setLevel(logging.INFO)
    for name in ("aiohttp", "httpx", "httpcore", "googleapiclient", "google.auth", "dotenv", "langsmith"):
        logging.getLogger(name).propagate = False
        logging.getLogger(name).addHandler(logging.NullHandler())
    try:
        if args.command == "list":
            # No configuration, secrets, connection or filesystem setup needed.
            print(json.dumps(catalog()))
            return 0
        env = {**dotenv_values(ENV_FILE), **os.environ}
        context, agents = configure(env, project_root(env))
        worker = agents.worker(args.agent)
        mode = worker_mode(env)
        if args.command == "check":
            print(
                json.dumps(
                    dict(mode=mode, agents=agents.catalog(), database_exists=context.store.path.is_file())
                )
            )
            return 0
        if mode != "external":
            raise SystemExit("Set WORKER_MODE=external for both processes before starting.")
        if not context.store.path.is_file() or not context.projects.is_dir():
            raise SystemExit(
                "Missing existing database or projects. Initialize with the Discord adapter first."
            )
        # Do not pass the Discord token down to models or media subprocesses.
        os.environ.pop("DISCORD_BOT_TOKEN", None)
        for name in (
            "GOOGLE_APPLICATION_CREDENTIALS",
            "AVENGENT_PROJECT_ID",
            "WIKI_CONTACT",
            "PIXABAY_API_KEY",
            "PEXELS_API_KEY",
            "STOCK_VIDEO_PROVIDER",
        ):
            if env.get(name) is not None:
                os.environ.setdefault(name, env[name])
        with production_lock(context.store.path):
            context.store.setup()
            context.store.bind_production()
            asyncio.run(serve(worker, args.command == "once", context))
    except Exception as exc:
        log("worker_failed", exc, agent=AGENT_ID)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
