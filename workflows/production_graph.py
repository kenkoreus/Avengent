"""SQLite leases and durable WAV checkpoints are shared across graph invocations."""

import asyncio
import tempfile
from typing import TypedDict

from langgraph.graph import END, START, StateGraph
from langsmith import tracing_context

from agents.production.artifacts import record
from agents.production.voice import mix, plan, prepare
from services.tts.engine import generate_scenes


class State(TypedDict):
    phase: str


async def render_voice_job(store, root, job, renderer=None):
    items = plan(job["script"])
    audio, cache, pending = await asyncio.to_thread(prepare, root, job, items)
    total = len(items)

    def progress():
        done = total - sum(not (cache / f"{i['index']:03}.wav").exists() for i in pending)
        store.update_voice(job, total=total, done=done)

    async def synthesize(state):
        await asyncio.to_thread(progress)
        if pending:
            with tempfile.TemporaryDirectory(dir=audio) as tmp:
                await (renderer or generate_scenes)(pending, tmp + "/output", checkpoint_dir=cache)
        return {"phase": "mixed_input"}

    def finish(state):
        target = audio / f"v{job['version']}"
        with tempfile.TemporaryDirectory(dir=audio) as tmp:
            stage = audio / tmp / "master"
            seconds = mix(audio, cache, job, items, stage)
            store.update_voice(job, done=total)
            if target.exists():
                if (
                    not (target / "narration.wav").is_file()
                    or (target / "timeline.json").read_bytes() != (stage / "timeline.json").read_bytes()
                ):
                    raise ValueError("Conflicting voice revision")
            else:
                record(stage, job["task_id"], job["script_version"], job["version"], "voice", job["version"])
                stage.rename(target)
            store.update_voice(
                job,
                state="WAITING_VOICE_APPROVAL",
                release=True,
                due=0,
                seconds=seconds,
                done=total,
                total=total,
                error=None,
                attempts=0,
            )
        return {"phase": "waiting"}

    builder = StateGraph(State)
    builder.add_node("voice", synthesize)
    builder.add_node("timeline", finish)
    builder.add_edge(START, "voice")
    builder.add_edge("voice", "timeline")
    builder.add_edge("timeline", END)
    with tracing_context(enabled=False):
        task = asyncio.create_task(builder.compile().ainvoke({"phase": "start"}))
        try:
            while not (await asyncio.wait([task], timeout=5))[0]:
                await asyncio.to_thread(progress)
            await task
        finally:
            if not task.done():
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
