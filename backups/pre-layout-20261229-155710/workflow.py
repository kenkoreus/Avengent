"""Local LangGraph scheduler. Business data and side effects live in Store."""
from contextlib import asynccontextmanager
from pathlib import Path
from typing import TypedDict

from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt
from langsmith import tracing_context

from improvement import PHASE
from storage import DECISIONS, WAITING


class VideoState(TypedDict):
    task_id: str
    phase: str
    version: int
    step: str
    decision: str
    failed: bool


def checkpoint_path(store):
    path = Path(store.path).resolve()
    return path.with_name(path.name + ".checkpoints.sqlite3")


def config(key):
    return {"configurable": {"thread_id": key}, "recursion_limit": 12}


def content_graph(step):
    """A phase is the replay boundary. Keep intermediate responses out of the saver."""
    builder = StateGraph(VideoState)

    def operation(name):
        async def run(state):
            if step is None or state["task_id"] != step.job["task_id"]:
                raise RuntimeError("Unleased content node")
            await step.run_node(name)
            return {"step": name, "failed": bool(step.error)}
        return run

    for name in ("researcher", "refiner", "writer", "critic"):
        builder.add_node(name, operation(name))
    routes = {"RESEARCHING": "researcher", PHASE: "refiner", "SCRIPT_DRAFTING": "writer"}
    builder.add_conditional_edges(START, lambda s: routes[s["phase"]], list(routes.values()))
    builder.add_edge("researcher", END)
    def after(next_node):
        return lambda state: END if state["failed"] else next_node

    for name, following in (("refiner", "writer"), ("writer", "critic")):
        builder.add_conditional_edges(name, after(following), [END, following])
    builder.add_edge("critic", END)
    # Inherit the parent saver, with a distinct subgraph namespace per invocation.
    return builder.compile()


def approval(state):
    # LangGraph re-enters this function on resume. No external effects before interrupt.
    expected = {"task_id": state["task_id"], "version": state["version"]}
    decision = interrupt(expected)
    if (not isinstance(decision, dict) or decision.get("action") not in DECISIONS
            or any(decision.get(k) != v for k, v in expected.items())):
        raise ValueError("Mismatched review")
    return {"decision": decision["action"], "phase": DECISIONS[decision["action"]], "step": "decided"}


def compile_workflow(saver, step=None):
    builder = StateGraph(VideoState)
    builder.add_node("content", content_graph(step))
    builder.add_node("approval", approval)
    builder.add_conditional_edges(START, lambda state: "approval" if state["phase"] == WAITING else "content",
                                  ["approval", "content"])
    builder.add_edge("content", END)
    builder.add_edge("approval", END)
    return builder.compile(checkpointer=saver)


@asynccontextmanager
async def local_graph(store, step=None):
    # Disable external tracing even if enabled in the parent shell.
    with tracing_context(enabled=False):
        async with AsyncSqliteSaver.from_conn_string(str(checkpoint_path(store))) as saver:
            yield compile_workflow(saver, step)


def initial(key, phase, version):
    return VideoState(task_id=key, phase=phase, version=version, step="start", decision="", failed=False)


async def run_content(step):
    job = step.job
    key = job["task_id"]
    async with local_graph(step.store, step) as graph:
        # Never resume a stale writer checkpoint. Store.take owns uncertain-call recovery.
        state = await graph.ainvoke(initial(key, job["phase"], job["script_version"]),
                                    config(key), durability="sync")
        if state["step"] not in ("researcher", "critic") and not step.error:
            raise RuntimeError("Incomplete content phase")


async def sync_review(store, signal):
    key, version, action = signal["task_id"], signal["version"], signal["action"]
    cfg = config(key)
    async with local_graph(store) as graph:
        saved = await graph.aget_state(cfg)
        same = saved.values.get("version") == version and saved.values.get("task_id") == key
        if same and saved.values.get("decision") == action and not saved.next:
            return  # Checkpoint committed but the business queue acknowledgement was lost.
        if not (same and saved.interrupts and saved.values.get("phase") == WAITING):
            # A missing checkpoint can be reconstructed from the versioned business record.
            await graph.ainvoke(initial(key, WAITING, version), cfg, durability="sync")
            saved = await graph.aget_state(cfg)
        if (len(saved.interrupts) != 1 or saved.interrupts[0].value !=
                {"task_id": key, "version": version}):
            raise RuntimeError("Approval checkpoint unavailable")
        if action != "wait":
            value = {"task_id": key, "version": version, "action": action}
            result = await graph.ainvoke(Command(resume=value), cfg, durability="sync")
            if result.get("decision") != action or result.get("phase") != DECISIONS[action]:
                raise RuntimeError("Approval reconciliation failed")

