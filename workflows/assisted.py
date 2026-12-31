"""One leased LangGraph node at a time. No YouTube writes in the worker."""

import asyncio
import json
import time
from dataclasses import dataclass, field
from pathlib import Path

from langgraph.graph import END, START, StateGraph
from langsmith import tracing_context

from agents.growth import publisher, seo
from agents.production.editor import render
from agents.production.review import review
from agents.production.selection import select_assets
from agents.production.storyboard import media_slots, storyboard
from core.exceptions import InvalidAction
from core.logging import log
from infrastructure.assisted import ACTIVE, change, take
from infrastructure.repositories import Store


@dataclass
class ProductionContext:
    """Dependencies of the YouTube workflow, shared with interactive operations."""

    store: Store
    projects: Path
    admin: int
    render_lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    visual_active: set[str] = field(default_factory=set)


def args(context, row):
    return context.store, context.projects, context.admin, row["task_id"]


def current(context, row):
    folder, status = review(args(context, row), "preview", None, None)
    if folder.name != row["revision"]:
        raise InvalidAction("Bản dựng đã thay đổi.")
    return folder, status


def render_once(context, row):
    inputs = args(context, row)
    stamp = f"{row['task_id']}:{row['generation']}"
    try:
        folder, status = review(inputs, "preview", None, None)
        marker = folder / "production.json"
        if status == "pending" and marker.exists() and json.loads(marker.read_text())["id"] == stamp:
            return folder
    except InvalidAction:
        pass
    if not row["public_visuals"]:
        from services.media.library import choose_local

        folder, board = storyboard(*inputs)
        slots = list(media_slots(board))
        choose_local(folder, slots, slots)
    from workflows.critic import improve

    effects, highlight = bool(row["effects"]), bool(row["highlight"])
    folder = render(*inputs, production_id=stamp, effects=effects, highlight=highlight)
    return improve(inputs, folder, stamp, effects, highlight)


def package(context, row):
    folder, status = current(context, row)
    if status != "pending":
        raise InvalidAction("Bản dựng đã được xử lý.")
    report = json.loads((folder / "quality.json").read_text("utf8"))
    if "peak" in report["warnings"] and row["effects"] and not row["attempts"]:
        return dict(stage="RENDER", effects=0, attempts=1)
    from tools.review_local import build

    seo.prepare(context.store.get(row["task_id"]), folder)
    build(folder)
    return dict(stage="REVIEW", attempts=0)


def check_hd(row):
    if row["youtube"] in ("public", "scheduled"):
        return dict(stage="FINISHED")
    if row["youtube"] != "private" or not row["video_id"]:
        raise InvalidAction("Kiểm tra YouTube Studio.")
    video = row["video_id"]
    (item,) = (
        publisher.client()
        .videos()
        .list(part="status,contentDetails,processingDetails", id=video)
        .execute(num_retries=0)["items"]
    )
    publisher.verified_state(item, video, "upload", None)
    if item["status"]["uploadStatus"] in ("failed", "rejected", "deleted"):
        raise InvalidAction("YouTube từ chối xử lý.")
    if item["status"]["uploadStatus"] == "processed" and item["contentDetails"]["definition"] == "hd":
        return dict(stage="PRIVATE")
    attempts = row["attempts"] + 1
    return dict(
        stage="CHECK_HD",
        due=time.time() + min(300, 30 * attempts),
        attempts=attempts,
        paused=int(attempts >= 24),
        error="HD_PENDING" if attempts >= 24 else None,
    )


async def execute(context, row):
    async def select(_):
        key = row["task_id"]
        if key in context.visual_active:
            raise InvalidAction("Đang chọn hình.")
        context.visual_active.add(key)
        try:
            folder, board = await asyncio.to_thread(storyboard, *args(context, row))
            slots = list(media_slots(board))
            await select_assets(folder, slots, slots)
            return dict(stage="RENDER", attempts=0)
        finally:
            context.visual_active.discard(key)

    async def encode(_):
        async with context.render_lock:
            folder = await asyncio.to_thread(render_once, context, row)
        return dict(stage="PACKAGE", revision=folder.name)

    graph = StateGraph(dict)
    for name, fn in zip(
        ACTIVE, (select, encode, lambda _: package(context, row), lambda _: check_hd(row)), strict=True
    ):
        graph.add_node(name, fn)
        graph.add_edge(name, END)
    graph.add_conditional_edges(START, lambda state: state["stage"], list(ACTIVE))
    with tracing_context(enabled=False):
        return await graph.compile().ainvoke(dict(stage=row["stage"]))


async def tick(context):
    row = await asyncio.to_thread(take, context.store)
    if not row:
        return False
    task = asyncio.create_task(execute(context, row))
    try:
        while not (await asyncio.wait([task], timeout=25))[0]:
            await asyncio.to_thread(change, context.store, row, due=time.time() + 120)
        result = await task
    except Exception as exc:
        log("assisted_failed", exc, task=row["task_id"], stage=row["stage"])
        retry = row["attempts"] < 1 and not isinstance(exc, InvalidAction)
        result = dict(
            stage=row["stage"],
            attempts=row["attempts"] + 1,
            error=type(exc).__name__,
            paused=int(not retry),
            due=time.time() + 15,
        )
    await asyncio.to_thread(change, context.store, row, **({"token": None, "due": 0, "error": None} | result))
    return True


async def run_worker(context: ProductionContext, shutdown, ready=None):
    while not shutdown.is_set():
        try:
            if (ready is None or ready()) and await tick(context):
                continue
        except Exception as exc:
            log("production_failed", exc)
        try:
            await asyncio.wait_for(shutdown.wait(), timeout=2)
        except TimeoutError:
            pass
