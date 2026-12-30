"""One leased business phase. Both schedulers use the same guarded operations."""

import asyncio
import json
import logging
import time
from dataclasses import asdict

import aiohttp

from agents.content.critic import enrich
from agents.content.refiner import PHASE, revision_job
from agents.content.researcher import collect
from agents.content.writer import input_estimate, parse, request
from core.exceptions import Pause, ValidationError
from core.state import Diagnostics
from services.llm.base import Provider
from services.memory.notes import preferences
from services.research.sources import expand_sources


class ContentStep:
    """Transient data only. Prompts, keys and response bodies never enter graph state."""

    def __init__(self, store, job, settings, provider: Provider, search):
        self.store, self.job, self.settings = store, job, settings
        self.provider, self.search = provider, search
        self.trace = Diagnostics()
        self.start = time.monotonic()
        self.details = {}
        self.inputs = self.outputs = 0
        self.error = self.call = self.result = self.retrieval = None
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

    async def reserve(self):
        if self.call is not None:
            raise Pause("UNKNOWN")
        reservation = await asyncio.to_thread(
            self.store.reserve,
            self.job,
            self.settings.model,
            self.settings.daily,
            self.settings.maximum,
            rpm=self.settings.rpm,
            tpm=self.settings.tpm,
            tokens=input_estimate(self.payload),
            settings=self.settings,
        )
        if isinstance(reservation, str):
            raise Pause(reservation)
        self.call = reservation
        self.start = time.monotonic()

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
        self.text, self.inputs, self.outputs = await self.provider.generate(
            self.payload, before_send=self.reserve, diagnostics=self.trace
        )
        self.trace.stage = "usage_check"
        if self.inputs > self.settings.input_limit or self.outputs > self.settings.output_limit:
            raise Pause("TOKEN_LIMIT")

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
        self.details["quality_score"] = self.result["quality"]["score"]

    def failed(self, exc):
        self.details["error_type"] = type(exc).__name__
        if isinstance(exc, ValidationError):
            self.details.update(validation_path=exc.path, rule=exc.rule)
        elif isinstance(exc, json.JSONDecodeError):
            self.details.update(validation_path="$", line=exc.lineno, column=exc.colno)
        if isinstance(exc, Pause):
            self.error = str(exc)
            self.retry = self.trace.stage == "gemini_http" and self.trace.http_status in (500, 502, 503, 504)
        elif isinstance(exc, (aiohttp.ClientConnectorError, ConnectionRefusedError)):
            self.error, self.retry = "NETWORK", True
        elif isinstance(exc, (TimeoutError, aiohttp.ClientError, OSError)):
            self.error = "UNKNOWN" if self.call else "NETWORK"
            self.retry = self.call is None
        elif isinstance(exc, (KeyError, IndexError, TypeError, ValueError)):
            self.error, self.retry = "INVALID_RESPONSE", not self.improving
        else:
            self.error = "PROCESSING_ERROR"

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
                self.error = "UNKNOWN" if self.call else "CHECKPOINT_ERROR"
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
        elapsed = int((time.monotonic() - self.start) * 1000)
        await asyncio.to_thread(
            self.store.complete,
            self.job,
            self.result,
            self.error,
            retry,
            self.call,
            (elapsed, self.inputs, self.outputs),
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
                    input_tokens=self.inputs,
                    output_tokens=self.outputs,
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
