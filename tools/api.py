"""Manage per-agent operator grants or start the loopback API explicitly."""

import argparse
import getpass
import logging
import os
import sys
import warnings

from aiohttp import web
from dotenv import dotenv_values

from agents.production.artifacts import AGENT_ID
from core.config import ENV_FILE, Settings, channel_scope, database_path
from infrastructure.api_access import Access
from infrastructure.repositories import Store
from infrastructure.storage import project_root
from integrations.api.server import create_app


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    grant = commands.add_parser("grant")
    grant.add_argument("role", choices=["admin", "viewer"])
    grant.add_argument("--hours", type=int, default=8)
    revoke = commands.add_parser("revoke")
    revoke.add_argument("actor", type=int)
    for command in (grant, revoke):
        command.add_argument("--agent", choices=[AGENT_ID], default=AGENT_ID)
    serve = commands.add_parser("serve")
    serve.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    for name in ("dotenv", "aiohttp"):
        logger = logging.getLogger(name)
        logger.propagate = False
        logger.addHandler(logging.NullHandler())
    env = {**dotenv_values(ENV_FILE), **os.environ}
    path = database_path(env).resolve()
    if not path.is_file():
        raise SystemExit("Initialize the application database first.")
    scope = channel_scope(env)
    access = Access(path, scope=scope)
    if args.command == "grant":
        if not sys.stdin.isatty():
            raise SystemExit("Use an interactive terminal.")
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            token = getpass.getpass("Private random token (hidden): ")
        actor = access.grant(token, args.agent, args.role, args.hours)
        print(f"Granted {args.role} to operator {actor} for {args.hours}h.")
    elif args.command == "revoke":
        print("Grants revoked:", access.revoke(args.actor, args.agent))
    else:
        if not access.path.is_file() or not 1 <= args.port <= 65535:
            raise SystemExit("Check grants and port.")
        settings = Settings.read(env)
        limits = (settings.maximum, settings.daily) if settings else None
        store = Store(path, scope=scope)
        projects = project_root(env)
        store.setup_catalog()
        app = create_app(store, access, limits=limits, projects=projects)
        web.run_app(app, host="127.0.0.1", port=args.port, access_log=None)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        raise SystemExit(f"API failed: {type(exc).__name__}") from None
