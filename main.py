"""Configure the Discord process only when explicitly started."""

import logging
import os
from contextlib import nullcontext

from dotenv import load_dotenv

from core.config import ENV_FILE, Settings, channel_scope, config, worker_mode
from core.logging import log
from core.runtime import production_lock
from infrastructure.storage import project_root
from integrations.discord.client import AgentBot


def configured_bot():
    load_dotenv(ENV_FILE)
    token, guild, admin, path = config(os.environ)
    engine = os.getenv("WORKFLOW_ENGINE", "langgraph").strip().lower()
    bot = AgentBot(guild, admin, path, Settings.read(os.environ), engine, projects=project_root())
    bot.store.scope = channel_scope(os.environ)
    bot.external_worker = worker_mode(os.environ) == "external"
    return bot, token, path.resolve()


def main():
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    # Avoid third-party exception text and request URLs in console output.
    for name in ("discord", "dotenv", "asyncio", "aiohttp"):
        logger = logging.getLogger(name)
        logger.propagate = False
        logger.addHandler(logging.NullHandler())
    try:
        bot, token, path = configured_bot()
        with nullcontext() if bot.external_worker else production_lock(path):
            bot.run(token, log_handler=None)
    except Exception as exc:
        log("startup_or_runtime_failed", exc)
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
