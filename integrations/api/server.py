"""Opt-in loopback operations API. No provider calls or publishing routes."""

import asyncio
import json
import re

from aiohttp import web

from agents.content.writer import FIELDS
from agents.production.artifacts import AGENT_ID
from core.exceptions import InvalidAction
from core.logging import log
from core.state import DECISIONS
from integrations.api.artifacts import routes
from workflows.registry import catalog

# aiohttp 3.12 uses strings for request-local values.
_key = getattr(web, "RequestKey", str)
ACTOR, ROLES, TASK, ACTION = map(_key, ("actor", "roles", "task", "action"))


def decision(body):
    if not isinstance(body, dict):
        raise ValueError
    version, action = body.get("version"), body.get("action")
    if (
        type(version) is not int
        or not 1 <= version < 2**63
        or not isinstance(action, str)
        or action not in DECISIONS
    ):
        raise ValueError
    feedback = None
    if action == "revise":
        sections, text = body.get("sections"), body.get("feedback")
        if (
            not isinstance(text, str)
            or not text.strip()
            or len(text) > 1200
            or not isinstance(sections, list)
            or not sections
            or len(sections) > len(FIELDS)
            or not all(isinstance(k, str) and k in FIELDS for k in sections)
            or len(set(sections)) != len(sections)
        ):
            raise ValueError
        feedback = dict(sections=sections, feedback=text)
    if set(body) != {"version", "action"} | set(feedback or {}):
        raise ValueError
    return version, action, feedback


def create_app(store, access, *, limits=None, projects=None):
    if store.scope != access.scope:
        raise ValueError("Channel mismatch")

    async def authorize(request):
        headers = request.headers.getall("Authorization", [])
        if len(headers) != 1 or not headers[0].startswith("Bearer "):
            raise web.HTTPUnauthorized()
        identity = await asyncio.to_thread(access.authenticate, headers[0][7:])
        if not identity:
            raise web.HTTPUnauthorized()
        actor, roles = identity
        request[ACTOR] = actor
        return roles

    @web.middleware
    async def guard(request, handler):
        try:
            if request.query_string or "Origin" in request.headers:
                raise web.HTTPForbidden()
            request[ROLES] = await authorize(request)
            agent = request.match_info.get("agent")
            if agent is not None:
                if agent != AGENT_ID or agent not in request[ROLES]:
                    raise web.HTTPNotFound()
                task_id = request.match_info.get("task")
                if task_id and not await asyncio.to_thread(store.in_scope, task_id):
                    raise web.HTTPNotFound()
                if request[ROLES][agent] != "admin" and request.match_info.route.name not in {
                    "artifacts",
                    "history",
                    "download",
                }:
                    raise web.HTTPForbidden()
            response = await handler(request)
        except web.HTTPException as exc:
            response = web.json_response({"error": "request_denied"}, status=exc.status)
        except FileNotFoundError:
            response = web.json_response({"error": "not_found"}, status=404)
        except InvalidAction:
            response = web.json_response({"error": "decision_conflict"}, status=409)
        except Exception as exc:
            log("api_failed", exc)
            response = web.json_response({"error": "unavailable"}, status=503)
        response.headers["Cache-Control"] = "no-store"
        if request.method == "POST" or response.status >= 400:
            log(
                "api_request",
                actor=request.get(ACTOR),
                status=response.status,
                route=request.match_info.route.name,
                task=request.get(TASK),
                action=request.get(ACTION),
            )
        return response

    async def agents(request):
        roles = request[ROLES]
        return web.json_response(
            [
                dict(agent_id=a["agent_id"], title=a["title"], role=roles[a["agent_id"]], scope=store.scope)
                for a in catalog()
                if a["agent_id"] in roles
            ]
        )

    async def recent(request):
        rows = await asyncio.to_thread(store.scoped_recent)
        return web.json_response([dict(row) for row in rows])

    async def task(request):
        key = request.match_info["task"]
        if not re.fullmatch(r"AVG-[A-F0-9]{8}", key):
            raise web.HTTPNotFound()
        request[TASK] = key
        if request.method == "POST":
            if request.content_type != "application/json":
                raise web.HTTPUnsupportedMediaType()
            try:
                version, action, feedback = decision(json.loads((await request.read()).decode("utf8")))
            except (ValueError, RecursionError):
                raise web.HTTPBadRequest() from None
            request[ACTION] = action
            # Recheck after reading a potentially slow body.
            roles = await authorize(request)
            if roles.get(AGENT_ID) != "admin":
                raise web.HTTPForbidden()
            status = await asyncio.to_thread(
                store.decide, key, version, request[ACTOR], action, feedback, limits, voice=True
            )
            return web.json_response(dict(task_id=key, version=version, status=status))
        row = await asyncio.to_thread(store.get, key)
        if row is None:
            raise web.HTTPNotFound()
        return web.json_response(
            {k: row[k] for k in ("task_id", "topic", "status", "script_version", "script", "updated_at")}
        )

    app = web.Application(middlewares=[guard], client_max_size=16384)
    app.router.add_get("/v1/agents", agents, name="agents")
    path = "/v1/agents/{agent}/tasks"
    app.router.add_get(path, recent, name="recent")
    app.router.add_get(path + "/{task}", task, name="task")
    app.router.add_post(path + "/{task}/decision", task, name="decision")
    if projects is not None:
        routes(app, store, projects, ROLES, ACTOR, authorize)
    return app
