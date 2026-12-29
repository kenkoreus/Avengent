"""Configure the Discord process only when explicitly started."""

import logging
import os

from dotenv import load_dotenv

from avengent.config import ENV_FILE, Settings, config
from avengent.discord_bot.client import AgentBot
from avengent.logging import log


def main():
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    # Avoid third-party exception text and request URLs in console output.
    for name in ("discord", "dotenv", "asyncio", "aiohttp"):
        logger = logging.getLogger(name)
        logger.propagate = False
        logger.addHandler(logging.NullHandler())
    try:
        load_dotenv(ENV_FILE)
        token, guild, admin, path = config(os.environ)
        engine = os.getenv("WORKFLOW_ENGINE", "legacy").strip().lower()
        AgentBot(guild, admin, path, Settings.read(os.environ), engine).run(token, log_handler=None)
    except Exception as exc:
        log("startup_or_runtime_failed", exc)
        raise SystemExit(1) from None
