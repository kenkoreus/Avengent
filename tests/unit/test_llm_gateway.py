import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

from core.exceptions import Pause, ValidationError
from services.llm.gateway import Gateway, input_estimate


class GatewayTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.payload = {"text": "Tóm tắt bài học"}
        self.settings = SimpleNamespace(
            model="mock", daily=10, maximum=3, rpm=2, tpm=5000, input_limit=1500, output_limit=200
        )
        self.reserve = Mock(return_value=42)
        self.send = AsyncMock(return_value=("summary", 50, 10))

        async def generate(payload, *, before_send, diagnostics):
            await before_send()
            return await self.send(payload)

        self.provider = SimpleNamespace(generate=generate)
        self.gateway = Gateway(self.provider, self.settings, self.reserve)

    async def test_non_video_agent_single_use(self):
        results = await asyncio.gather(
            *(self.gateway.generate(self.payload) for _ in range(2)), return_exceptions=True
        )
        self.assertIn("summary", results)
        self.assertEqual(sum(isinstance(r, Pause) for r in results), 1)
        self.reserve.assert_called_once_with(
            "mock", 10, 3, rpm=2, tpm=5000, tokens=input_estimate(self.payload), settings=self.settings
        )
        self.assertEqual(self.gateway.usage()[1:], (50, 10))
        self.send.assert_awaited_once()

    async def test_denied_before_send(self):
        self.reserve.return_value = "DAILY_LIMIT"
        with self.assertRaisesRegex(Pause, "DAILY_LIMIT"):
            await self.gateway.generate(self.payload)
        self.send.assert_not_awaited()

    async def test_over_budget_before_provider(self):
        self.settings.input_limit = 1
        with self.assertRaisesRegex(Pause, "INPUT_LIMIT"):
            await self.gateway.generate(self.payload)
        self.reserve.assert_not_called()

    async def test_timeout_preserves_call_without_retry(self):
        self.send.side_effect = TimeoutError()
        with self.assertRaises(TimeoutError) as caught:
            await self.gateway.generate(self.payload)
        self.assertEqual(self.gateway.call, 42)
        self.assertEqual(self.gateway.failure(caught.exception, retry_invalid=True), ("UNKNOWN", False))
        self.send.assert_awaited_once()

    async def test_missing_reservation_rejects_response(self):
        self.provider.generate = AsyncMock(return_value=("summary", 1, 1))
        with self.assertRaisesRegex(Pause, "UNKNOWN"):
            await self.gateway.generate(self.payload)

    async def test_usage_overrun_retains_counts(self):
        self.send.return_value = ("summary", 20, 201)
        with self.assertRaisesRegex(Pause, "TOKEN_LIMIT"):
            await self.gateway.generate(self.payload)
        self.assertEqual(self.gateway.usage()[1:], (20, 201))

    async def test_malformed_usage(self):
        self.send.return_value = ("summary", -1, 2)
        with self.assertRaises(ValidationError):
            await self.gateway.generate(self.payload)
        self.assertEqual(self.gateway.usage()[1:], (0, 0))
