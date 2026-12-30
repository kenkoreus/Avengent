"""Gemini text generation with required billing preflight."""

import asyncio
import json
import logging
import os
from pathlib import Path

import aiohttp

from core.exceptions import Pause, ValidationError
from core.state import Diagnostics
from services.billing.guard import billing_check

FREE_TEXT_MODEL = "gemini-3.1-flash-lite"


def enforce_free_text(model, payload, output_limit):
    """Only the reviewed text endpoint and text/JSON options are eligible for preflight."""

    def text_only(content):
        return (
            isinstance(content, dict)
            and set(content) <= {"role", "parts"}
            and isinstance(content.get("parts"), list)
            and bool(content["parts"])
            and all(
                isinstance(part, dict) and set(part) == {"text"} and isinstance(part["text"], str)
                for part in content["parts"]
            )
        )

    if (
        model != FREE_TEXT_MODEL
        or not isinstance(payload, dict)
        or set(payload) - {"contents", "systemInstruction", "generationConfig"}
    ):
        raise Pause("BILLING_BLOCKED")
    config = payload.get("generationConfig", {})
    if (
        not isinstance(config, dict)
        or set(config) - {"responseMimeType", "responseJsonSchema", "maxOutputTokens"}
        or config.get("responseMimeType", "text/plain") not in ("text/plain", "application/json")
        or type(config.get("maxOutputTokens")) is not int
        or not 1 <= config["maxOutputTokens"] <= output_limit
        or not isinstance(payload.get("contents"), list)
        or not payload["contents"]
        or not all(text_only(item) for item in payload["contents"])
        or ("systemInstruction" in payload and not text_only(payload["systemInstruction"]))
    ):
        raise Pause("BILLING_BLOCKED")


class Gemini:
    def __init__(self, settings):
        self.settings = settings

    async def preflight(self):
        try:
            if "GOOGLE_APPLICATION_CREDENTIALS" in os.environ:
                path = Path(os.environ["GOOGLE_APPLICATION_CREDENTIALS"])
                if not path.is_absolute():
                    raise Pause("BILLING_UNVERIFIED")
            else:
                path = Path(os.environ["APPDATA"]) / "gcloud" / "application_default_credentials.json"
            credentials = json.loads(await asyncio.to_thread(path.read_text, encoding="utf-8-sig"))
            async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10)) as session:
                await billing_check(session, self.settings.key, credentials)
        except Pause:
            raise
        except Exception as exc:
            logging.warning(json.dumps(dict(event="billing_preflight_failed", error=type(exc).__name__)))
            raise Pause("BILLING_UNVERIFIED") from None

    async def generate(self, payload, *, before_send=None, diagnostics=None):
        # Direct callers and the Discord worker pass through the same check.
        diagnostics = diagnostics or Diagnostics()
        diagnostics.stage = "billing_preflight"
        enforce_free_text(self.settings.model, payload, self.settings.output_limit)
        key = self.settings.key
        await self.preflight()
        if before_send is not None:
            diagnostics.stage = "quota_reservation"
            await before_send()
        if self.settings.key != key:
            raise Pause("BILLING_UNVERIFIED")
        enforce_free_text(self.settings.model, payload, self.settings.output_limit)
        diagnostics.stage = "gemini_request"
        return await self._send(payload, diagnostics)

    async def _send(self, payload, diagnostics):
        enforce_free_text(self.settings.model, payload, self.settings.output_limit)
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{FREE_TEXT_MODEL}:generateContent"
        trace = aiohttp.TraceConfig()

        async def connecting(session, context, params):
            diagnostics.stage = "gemini_connect"

        async def sent(session, context, params):
            diagnostics.stage = "gemini_wait_headers"

        trace.on_connection_create_start.append(connecting)
        trace.on_request_chunk_sent.append(sent)
        timeout = aiohttp.ClientTimeout(total=self.settings.timeout_seconds)
        async with aiohttp.ClientSession(timeout=timeout, trace_configs=[trace]) as session:
            async with session.post(
                url, headers={"x-goog-api-key": self.settings.key}, json=payload, allow_redirects=False
            ) as response:
                diagnostics.http_status = response.status
                diagnostics.stage = "gemini_http"
                if response.status == 429:
                    raise Pause("QUOTA")
                if response.status >= 500:
                    raise Pause(f"PROVIDER_{response.status}")
                if response.status != 200:
                    raise Pause("PROVIDER_" + str(response.status))
                diagnostics.stage = "gemini_body"
                data = await response.json()
        diagnostics.stage = "gemini_envelope"
        if not isinstance(data, dict):
            raise ValidationError("$", "object")
        usage = data.get("usageMetadata", {})
        candidates = data.get("candidates")
        if not isinstance(candidates, list) or not candidates or not isinstance(candidates[0], dict):
            raise ValidationError("$.candidates[0]", "missing_candidate")
        candidate = candidates[0]
        reason = candidate.get("finishReason")
        if reason is not None:
            diagnostics.finish_reason = (
                reason if reason in ("STOP", "MAX_TOKENS", "SAFETY", "RECITATION") else "OTHER"
            )
        content = candidate.get("content")
        parts = content.get("parts") if isinstance(content, dict) else None
        if not isinstance(parts, list) or not all(isinstance(p, dict) for p in parts):
            raise ValidationError("$.candidates[0].content.parts", "missing_parts")
        counts = ("promptTokenCount", "candidatesTokenCount", "thoughtsTokenCount")
        if not isinstance(usage, dict) or any(
            type(usage.get(k, 0)) is not int or usage.get(k, 0) < 0 for k in counts
        ):
            raise ValidationError("$.usageMetadata", "invalid_usage")
        text = "".join(p["text"] for p in parts if not p.get("thought") and isinstance(p.get("text"), str))
        return (
            text,
            usage.get("promptTokenCount", 0),
            usage.get("candidatesTokenCount", 0) + usage.get("thoughtsTokenCount", 0),
        )
