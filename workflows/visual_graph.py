import asyncio

from langgraph.graph import END, START, StateGraph
from langsmith import tracing_context

from agents.production.visual import build, plan_job
from core.logging import log


async def visual_tick(store, root, send, *, delivery_only=False):
    job = await asyncio.to_thread(
        store.claim_visual, delivery_only=delivery_only, production_only=send is None
    )
    if not job:
        return False

    async def director(state):
        return {"plan": await asyncio.to_thread(plan_job, root, job)}

    async def render(state):
        folder = await asyncio.to_thread(build, root, job, state["plan"])
        return {"revision": folder.name}

    async def deliver(state):
        async with asyncio.timeout(90):
            from infrastructure.assisted import get_run

            if await asyncio.to_thread(get_run, store, job["task_id"]):
                return {"message": None}
            message = await send(job, root / job["task_id"] / "visuals" / state["revision"])
        return {"message": message.id}

    graph = StateGraph(dict)
    sending = bool(job["revision"])
    name = "deliver" if sending else "render"
    graph.add_node(name, deliver if sending else render)
    if sending:
        graph.add_edge(START, name)
    else:
        graph.add_node("director", director)
        graph.add_edge(START, "director")
        graph.add_edge("director", name)
    graph.add_edge(name, END)
    try:
        with tracing_context(enabled=False):
            result = await graph.compile().ainvoke({"revision": job["revision"]})
    except Exception as exc:
        log("visual_failed", exc, task=job["task_id"])
        retry = sending and job["attempts"] < 5
        await asyncio.to_thread(
            store.finish_visual,
            job,
            "VISUAL_SENDING" if retry else "VISUAL_FAILED",
            error=type(exc).__name__,
            delay=10 * 2 ** job["attempts"] if retry else None,
        )
    else:
        if sending:
            await asyncio.to_thread(store.finish_visual, job, "VISUAL_READY", message=result["message"])
        else:
            await asyncio.to_thread(
                store.finish_visual, job, "VISUAL_SENDING", revision=result["revision"], delay=0
            )
    return True
