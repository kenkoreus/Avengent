"""Internal artifact endpoints. Visibility and content are checked on every read."""

import asyncio

from aiohttp import web

from agents.production.artifacts import AGENT_ID
from agents.production.catalog import FILES, YouTubeOutputs
from infrastructure.artifact_catalog import Catalog


def routes(app, store, projects, roles_key, actor_key, authorize):
    catalog = Catalog(store)
    outputs = YouTubeOutputs(store, projects)
    scanning = asyncio.Lock()
    transfers = asyncio.Semaphore(2)

    async def page(request):
        admin = request[roles_key][AGENT_ID] == "admin"
        result = await asyncio.to_thread(catalog.page, AGENT_ID, admin, request.match_info.get("before"))
        return web.json_response(result)

    async def refresh(request):
        if scanning.locked():
            raise web.HTTPConflict()
        async with scanning:
            entries = await asyncio.to_thread(outputs.scan, request.match_info["task"])
            added = await asyncio.to_thread(catalog.index, entries)
        return web.json_response(dict(found=len(entries), added=added))

    async def visibility(request):
        share = request.match_info["change"] == "share"
        await asyncio.to_thread(
            catalog.visibility, AGENT_ID, request.match_info["entry"], request[actor_key], share
        )
        return web.json_response(dict(shared=share))

    async def download(request):
        if transfers.locked():
            raise web.HTTPTooManyRequests()
        async with transfers:
            return await send_file(request)

    async def send_file(request):
        admin = request[roles_key][AGENT_ID] == "admin"
        key = request.match_info["entry"]
        row, content = await asyncio.to_thread(catalog.download, AGENT_ID, key, admin, outputs.open)
        try:
            roles = await authorize(request)
            if AGENT_ID not in roles:
                raise web.HTTPNotFound()
            await asyncio.to_thread(catalog.lookup, AGENT_ID, key, roles[AGENT_ID] == "admin")
            headers = {
                "Content-Disposition": f'attachment; filename="{FILES[row["kind"]]}"',
                "Cache-Control": "no-store",
                "X-Content-Type-Options": "nosniff",
                "Content-Type": "application/octet-stream",
                "Content-Length": str(row["size"]),
            }
            if row["size"] <= 1024 * 1024:
                return web.Response(body=content.read(), headers=headers)
            response = web.StreamResponse(headers=headers)
            await response.prepare(request)
            while chunk := await asyncio.to_thread(content.read, 256 * 1024):
                await response.write(chunk)
            await response.write_eof()
            return response
        finally:
            await asyncio.to_thread(content.close)

    base = "/v1/agents/{agent}/artifacts"
    app.router.add_get(base, page, name="artifacts")
    app.router.add_get(base + "/before/{before}", page, name="history")
    app.router.add_post(base + "/refresh/{task}", refresh, name="refresh")
    app.router.add_post(base + "/{entry}/{change:share|revoke}", visibility, name="visibility")
    app.router.add_get(base + "/{entry}/download", download, name="download", allow_head=False)
