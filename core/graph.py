"""Local LangGraph scheduler. Business data and side effects live in Store."""

from contextlib import asynccontextmanager

from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt
from langsmith import tracing_context

from core.checkpoints import checkpoint_path
from core.state import DECISIONS, WAITING, VideoState
from workflows.content_graph import content_graph


def config(key):
    return {"configurable": {"thread_id": key}, "recursion_limit": 12}


def approval(state):
    # LangGraph re-enters this function on resume. No external effects before interrupt.
    expected = {"task_id": state["task_id"], "version": state["version"]}
    decision = interrupt(expected)
    if (
        not isinstance(decision, dict)
        or decision.get("action") not in DECISIONS
        or any(decision.get(k) != v for k, v in expected.items())
    ):
        raise ValueError("Mismatched review")
    return {"decision": decision["action"], "phase": DECISIONS[decision["action"]], "step": "decided"}


def compile_workflow(saver, step=None):
    builder = StateGraph(VideoState)
    builder.add_node("content", content_graph(step))
    builder.add_node("approval", approval)
    builder.add_conditional_edges(
        START, lambda state: "approval" if state["phase"] == WAITING else "content", ["approval", "content"]
    )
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
        state = await graph.ainvoke(
            initial(key, job["phase"], job["script_version"]), config(key), durability="sync"
        )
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
        if len(saved.interrupts) != 1 or saved.interrupts[0].value != {"task_id": key, "version": version}:
            raise RuntimeError("Approval checkpoint unavailable")
        if action != "wait":
            value = {"task_id": key, "version": version, "action": action}
            result = await graph.ainvoke(Command(resume=value), cfg, durability="sync")
            if result.get("decision") != action or result.get("phase") != DECISIONS[action]:
                raise RuntimeError("Approval reconciliation failed")
