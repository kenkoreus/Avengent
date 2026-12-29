"""Single background consumer. SQLite owns leases, budgets and checkpoints."""
import asyncio
import json
import logging
import time

import aiohttp

from generation import Diagnostics, Pause, ValidationError, parse, request
from research import research, expand_sources
from improvement import PHASE, revision_job
from quality import enrich


async def process(store, settings, provider, search):
    job = await asyncio.to_thread(store.take)
    if not job:
        return False
    call = error = result = None
    start = time.monotonic()
    inputs = outputs = 0
    retry = False
    trace = Diagnostics()
    details = {}
    improving = job["phase"] == PHASE
    try:
        # Leave room for optional source retrieval, billing and quota reservation
        # before generation, and for the final commit within the 180s lease.
        async with asyncio.timeout(120 if job["phase"] == "RESEARCHING" else 155):
            if job["phase"] == "RESEARCHING":
                sources, status = await research(job, search)
                if (not any(s["status"] == "OK" for s in sources)
                        and (status == "SEARCH_FAILED" or any(s["status"] == "FAILED" for s in sources))
                        and job["attempts"] < settings.retries):
                    raise OSError("retrieval")
                await asyncio.to_thread(store.researched, job, sources, status)
                return True
            if improving:
                details["improvement_round"] = job["round"]
                if job["round"] > settings.improvement_rounds:
                    raise Pause("ROUND_LIMIT")
                trace.stage = "improvement_plan"
                job = await asyncio.to_thread(revision_job, job)
                if (job["round"] == 1 and search and settings.search
                        and job["search"] not in ("SEARCH_FAILED", "DISABLED")
                        and any(i["code"] == "diversity" for i in job["feedback"]["issues"])):
                    trace.stage = "additional_research"
                    extra, outcome = await expand_sources(job, search)
                    await asyncio.to_thread(store.add_sources, job, extra, outcome)
                    job["sources"].extend(extra)
                    details["additional_search"] = outcome
            if not any(s["status"] == "OK" for s in job["sources"]):
                raise Pause("RESEARCH_INSUFFICIENT")
            trace.stage = "request_build"
            details["gemini_timeout_seconds"] = settings.timeout_seconds
            payload = request(job, settings)

            async def reserve():
                nonlocal call, start
                reservation = await asyncio.to_thread(store.reserve, job, settings.model,
                                                      settings.daily, settings.maximum)
                if isinstance(reservation, str):
                    raise Pause(reservation)
                call = reservation
                start = time.monotonic()

            text, inputs, outputs = await provider.generate(payload, before_send=reserve, diagnostics=trace)
            trace.stage = "usage_check"
            if inputs > settings.input_limit or outputs > settings.output_limit:
                raise Pause("TOKEN_LIMIT")
            trace.stage = "script_json"
            try:
                result = await asyncio.to_thread(parse, job, payload, text)
            except ValidationError:
                trace.stage = "script_validation"
                raise
            trace.stage = "evidence_check"
            if not result["facts"]:
                raise Pause("RESEARCH_INSUFFICIENT")
            trace.stage = "quality_review"
            result = await asyncio.to_thread(enrich, result)
            details["quality_score"] = result["quality"]["score"]
        trace.stage = "complete"
    except Exception as exc:
        details["error_type"] = type(exc).__name__
        if isinstance(exc, ValidationError):
            details.update(validation_path=exc.path, rule=exc.rule)
        elif isinstance(exc, json.JSONDecodeError):
            details.update(validation_path="$", line=exc.lineno, column=exc.colno)
        if isinstance(exc, Pause):
            error = str(exc)
        elif isinstance(exc, (aiohttp.ClientConnectorError, ConnectionRefusedError)):
            error, retry = "NETWORK", True
        elif isinstance(exc, (TimeoutError, aiohttp.ClientError, OSError)):
            error = "UNKNOWN" if call else "NETWORK"
            retry = call is None
        elif isinstance(exc, (KeyError, IndexError, TypeError, ValueError)):
            error, retry = "INVALID_RESPONSE", True
        else:
            error = "PROCESSING_ERROR"
    retry = retry and not improving and job["attempts"] < settings.retries
    elapsed = int((time.monotonic() - start) * 1000)
    await asyncio.to_thread(store.complete, job, result, error, retry, call, (elapsed, inputs, outputs), settings)
    logging.info(json.dumps(dict(event="pipeline", task=job["task_id"], model=settings.model,
                                 attempt=job["attempts"] + 1, retry_scheduled=retry, stage=trace.stage,
                                 http_status=trace.http_status, finish_reason=trace.finish_reason,
                                 status=error or "OK", latency_ms=elapsed, input_tokens=inputs,
                                 output_tokens=outputs, **details)))
    return True

