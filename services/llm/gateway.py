"""One guarded inference attempt. The durable scheduler owns retries and settlement."""

import asyncio
import json
import time

import aiohttp

from core.exceptions import Pause, ValidationError
from core.state import Diagnostics
from services.llm.base import Provider


def input_estimate(payload):
    return len(json.dumps(payload, ensure_ascii=False).encode()) + 512


class Gateway:
    """Create once per attempt. reserve is a synchronous, lease-bound quota transaction."""

    def __init__(self, provider: Provider, settings, reserve):
        self.provider = provider
        self.settings = settings
        self.reserve = reserve
        self.trace = Diagnostics()
        self.start = time.monotonic()
        self.call = None
        self.inputs = self.outputs = 0
        self._started = False

    async def generate(self, payload):
        if self._started:
            raise Pause("UNKNOWN")
        self._started = True
        settings = self.settings
        tokens = input_estimate(payload)
        if tokens > settings.input_limit:
            raise Pause("INPUT_LIMIT")
        requested = False

        async def before_send():
            nonlocal requested
            if requested:
                raise Pause("UNKNOWN")
            requested = True
            self.trace.stage = "quota_reservation"
            reservation = await asyncio.to_thread(
                self.reserve,
                settings.model,
                settings.daily,
                settings.maximum,
                rpm=settings.rpm,
                tpm=settings.tpm,
                tokens=tokens,
                settings=settings,
            )
            if isinstance(reservation, str):
                raise Pause(reservation)
            if type(reservation) is not int or reservation <= 0:
                raise Pause("UNKNOWN")
            self.call = reservation
            self.start = time.monotonic()

        text, inputs, outputs = await self.provider.generate(
            payload, before_send=before_send, diagnostics=self.trace
        )
        self.trace.stage = "usage_check"
        if self.call is None:
            raise Pause("UNKNOWN")
        if any(type(value) is not int or value < 0 for value in (inputs, outputs)):
            raise ValidationError("$.usageMetadata", "invalid_usage")
        self.inputs, self.outputs = inputs, outputs
        if inputs > settings.input_limit or outputs > settings.output_limit:
            raise Pause("TOKEN_LIMIT")
        return text

    def usage(self):
        return int((time.monotonic() - self.start) * 1000), self.inputs, self.outputs

    def failure(self, exc, *, retry_invalid):
        """Return a status and retry eligibility, never retry inside a provider call."""
        if isinstance(exc, Pause):
            transient = self.trace.stage == "gemini_http" and self.trace.http_status in (500, 502, 503, 504)
            return str(exc), transient
        if isinstance(exc, (aiohttp.ClientConnectorError, ConnectionRefusedError)):
            return "NETWORK", True
        if isinstance(exc, (TimeoutError, aiohttp.ClientError, OSError)):
            return ("UNKNOWN", False) if self.call is not None else ("NETWORK", True)
        if isinstance(exc, (KeyError, IndexError, TypeError, ValueError)):
            return "INVALID_RESPONSE", retry_invalid
        return "PROCESSING_ERROR", False
