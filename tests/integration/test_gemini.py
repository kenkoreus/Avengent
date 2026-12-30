"""Offline regressions for the old direct Gemini smoke test."""

import unittest
from unittest.mock import AsyncMock

from core.config import Settings
from core.exceptions import Pause
from services.llm.gemini import FREE_TEXT_MODEL, Gemini
from services.research.http import checked


class ZeroCost(unittest.IsolatedAsyncioTestCase):
    async def test_no_paid_options(self):
        provider = Gemini(Settings(FREE_TEXT_MODEL, "fixture"))
        provider.preflight = AsyncMock()
        provider._send = AsyncMock()
        reserve = AsyncMock()
        text = dict(contents=[dict(parts=[dict(text="hello")])], generationConfig=dict(maxOutputTokens=10))
        for change in [
            dict(tools=[dict(googleSearch={})]),
            dict(cachedContent="cache"),
            dict(serviceTier="PRIORITY"),
            dict(generationConfig=dict(maxOutputTokens=10, responseModalities=["IMAGE"])),
            dict(contents=[dict(parts=[dict(fileData={})])]),
        ]:
            with self.assertRaisesRegex(Pause, "BILLING_BLOCKED"):
                await provider.generate(text | change, before_send=reserve)
        provider.settings.model = "gemini-pro"
        with self.assertRaisesRegex(Pause, "BILLING_BLOCKED"):
            await provider.generate(text, before_send=reserve)
        provider.preflight.assert_not_awaited()
        provider._send.assert_not_awaited()
        reserve.assert_not_awaited()

    def test_unsigned_research_only(self):
        for field in ("api_key", "%61ccess_token", "X-Amz-Signature", "subscription-key"):
            with self.assertRaises(ValueError):
                checked("https://example.org/path?" + field + "=dummy")


if __name__ == "__main__":
    unittest.main()
