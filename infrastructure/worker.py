"""One leased business phase. Both schedulers use the same guarded operations."""

import asyncio
import json
import logging
from dataclasses import asdict

from agents.content.critic import enrich
from agents.content.idea_review import review_ideas
from agents.content.refiner import PHASE, revision_job
from agents.content.researcher import collect
from agents.content.writer import parse, request
from core.exceptions import Pause, ValidationError
from services.llm.base import Provider
from services.llm.gateway import Gateway
from services.memory.notes import preferences
from services.research.semantic import suggest
from services.research.sources import expand_sources


class ContentStep:
    """Transient data only. Prompts, keys and response bodies never enter graph state."""

    def __init__(self, store, job, settings, provider: Provider, search):
        self.store, self.job, self.settings = store, job, settings
        self.search = search
        self.gateway = Gateway(provider, settings, lambda *a, **kw: store.reserve(self.job, *a, **kw))
        self.trace = self.gateway.trace
        self.details = {}
        self.error = self.result = self.retrieval = None
        self.retry = False
        self.improving = job["phase"] == PHASE

    async def researcher(self):
        self.retrieval = await collect(self.job, self.search, self.settings.retries)

    async def refiner(self):
        job = self.job
        self.details["improvement_round"] = job["round"]
        if job["round"] > self.settings.improvement_rounds:
            raise Pause("ROUND_LIMIT")
        self.trace.stage = "improvement_plan"
        self.job = job = await asyncio.to_thread(revision_job, job)
        if (
            job["round"] == 1
            and job["attempts"] == 0
            and self.search
            and self.settings.search
            and job["search"] not in ("SEARCH_FAILED", "DISABLED")
            and any(i["code"] == "diversity" for i in job["feedback"]["issues"])
        ):
            self.trace.stage = "additional_research"
            extra, outcome = await expand_sources(job, self.search)
            await asyncio.to_thread(self.store.add_sources, job, extra, outcome)
            job["sources"].extend(extra)
            self.details["additional_search"] = outcome

    async def writer(self):
        if not any(s["status"] == "OK" for s in self.job["sources"]):
            raise Pause("RESEARCH_INSUFFICIENT")
        self.trace.stage = "request_build"
        self.details["gemini_timeout_seconds"] = self.settings.timeout_seconds
        guidance = (
            await asyncio.to_thread(preferences, self.store, self.job)
            if self.job["options"].get("memory_guild") or self.job["options"].get("lesson")
            else {}
        )
        self.payload = request(self.job, self.settings, guidance=guidance)
        self.text = await self.gateway.generate(self.payload)

    async def critic(self):
        self.trace.stage = "script_json"
        try:
            brief = await asyncio.to_thread(parse, self.job, self.payload, self.text)
        except ValidationError:
            self.trace.stage = "script_validation"
            raise
        self.trace.stage = "evidence_check"
        if not brief["facts"]:
            raise Pause("RESEARCH_INSUFFICIENT")
        self.trace.stage = "quality_review"
        self.result = await asyncio.to_thread(enrich, brief)
        if self.settings.idea_review:
            await asyncio.to_thread(review_ideas, self.result["quality"])
        if self.settings.semantic_review:
            await asyncio.to_thread(suggest, self.result)
        self.details["quality_score"] = self.result["quality"]["score"]

    def failed(self, exc):
        self.details["error_type"] = type(exc).__name__
        if isinstance(exc, ValidationError):
            self.details.update(validation_path=exc.path, rule=exc.rule)
        elif isinstance(exc, json.JSONDecodeError):
            self.details.update(validation_path="$", line=exc.lineno, column=exc.colno)
        self.error, self.retry = self.gateway.failure(exc, retry_invalid=not self.improving)

    async def run_node(self, name):
        # Do not propagate provider exceptions or request URLs into checkpoint writes.
        try:
            await getattr(self, name)()
        except Exception as exc:
            self.failed(exc)

    async def legacy(self):
        if self.job["phase"] == "RESEARCHING":
            await self.researcher()
            return
        if self.improving:
            await self.refiner()
        await self.writer()
        await self.critic()

    async def execute(self):
        graph = self.job["engine"] == "langgraph"
        try:
            async with asyncio.timeout(120 if self.job["phase"] == "RESEARCHING" else 155):
                if graph:
                    from core.graph import run_content

                    await run_content(self)
                else:
                    await self.legacy()
        except Exception as exc:
            if graph and not self.error:
                self.trace.stage = "workflow"
                self.details["error_type"] = type(exc).__name__
                self.error = "UNKNOWN" if self.gateway.call else "CHECKPOINT_ERROR"
            elif not self.error:
                self.failed(exc)

        # Only the leased SQLite transaction commits a phase or releases an outbox item.
        if not self.error and self.retrieval is not None:
            await asyncio.to_thread(self.store.researched, self.job, *self.retrieval)
            return
        if not self.error and self.result is None:
            self.error = "PROCESSING_ERROR"
        if not self.error:
            self.trace.stage = "complete"
        retry = self.retry and self.job["attempts"] < self.settings.retries
        elapsed, inputs, outputs = self.gateway.usage()
        await asyncio.to_thread(
            self.store.complete,
            self.job,
            self.result,
            self.error,
            retry,
            self.gateway.call,
            (elapsed, inputs, outputs),
            self.settings,
        )
        logging.info(
            json.dumps(
                dict(
                    event="pipeline",
                    task=self.job["task_id"],
                    model=self.settings.model,
                    engine=self.job["engine"],
                    attempt=self.job["attempts"] + 1,
                    retry_scheduled=retry,
                    status=self.error or "OK",
                    latency_ms=elapsed,
                    input_tokens=inputs,
                    output_tokens=outputs,
                    **asdict(self.trace),
                    **self.details,
                )
            )
        )


async def sync_one(store):
    signal = await asyncio.to_thread(store.claim_signal)
    if not signal:
        return False
    success = False
    try:
        async with asyncio.timeout(40):
            from core.graph import sync_review

            await sync_review(store, signal)
        success = True
    except Exception as exc:
        logging.error(
            json.dumps(
                dict(event="workflow_sync_failed", task=signal["task_id"], error_type=type(exc).__name__)
            )
        )
    finally:
        await asyncio.to_thread(store.finish_signal, signal, success)
    return True


async def process(store, settings, provider: Provider, search):
    if await sync_one(store):
        return True
    job = await asyncio.to_thread(store.take, engine=None, settings=settings)
    if not job:
        return False
    await ContentStep(store, job, settings, provider, search).execute()
    return True
