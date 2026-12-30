"""Common script fixtures and offline service doubles."""

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from core.config import Settings
from infrastructure.worker import process
from integrations.discord.client import AgentBot
from services.llm.gemini import Gemini

URL = "https://example.org/article"
QUOTE = "Ánh sáng mặt trời cung cấp năng lượng cho quá trình quang hợp ở cây xanh."
BRIEF = dict(
    titles=["Cây xanh", "Năng lượng", "Ánh sáng"],
    audience="Học sinh",
    objective="Giải thích quang hợp",
    hook="Cây lấy năng lượng từ đâu?",
    scenes=[dict(seconds=60, narration=QUOTE, visual="Minh họa lá cây", citations=[URL])],
    facts=[dict(quote=QUOTE, url=URL)],
    needs_verification=[],
    thumbnail="Lá cây",
    description="Tìm hiểu quang hợp",
    tags=["cây"],
    checklist=["Đối chiếu nguồn"],
)


def response(data, status=200):
    result = AsyncMock()
    result.__aenter__.return_value = result
    result.json.return_value = data
    result.status = status
    return result


class PipelineFixture(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.settings = Settings("gemini-3.1-flash-lite", "dummy", retries=0, improvement_rounds=0, use_buffer=False)
        self.bot = AgentBot(1, 2, Path(directory.name) / "demo.db", self.settings, engine="legacy")
        self.db = self.bot.store
        self.db.setup()
        self.provider = Gemini(self.settings)
        self.provider.preflight = AsyncMock()
        self.provider._send = AsyncMock()
        self.provider._send.return_value = (json.dumps(BRIEF), 100, 80)
        self.search = AsyncMock()
        self.search.name = "WIKIPEDIA"
        self.search.find.return_value = [URL]
        mock = patch("services.research.http.fetch", new_callable=AsyncMock)
        self.http = mock.start()
        self.addCleanup(mock.stop)
        self.http.return_value = (
            URL,
            "text/html",
            "<title>Leaf</title><script>bad</script><p>" + QUOTE + "</p>",
        )
        self.interaction = SimpleNamespace(
            user=SimpleNamespace(id=2),
            guild_id=1,
            client=self.bot,
            channel_id=4,
            response=AsyncMock(),
            followup=AsyncMock(),
            edit_original_response=AsyncMock(),
        )

    async def create(self, **options):
        command = self.bot.tree.get_command("create-video", guild=self.bot.guild)
        await command.callback(self.interaction, "Quang hợp", references=URL, duration=1, **options)
        self.interaction.response.defer.assert_awaited()
        key = self.db.recent()[0]["task_id"]
        self.assertEqual(self.db.get(key)["status"], "NEW")
        return key

    async def step(self):
        return await process(self.db, self.settings, self.provider, self.search)

    async def draft(self, **options):
        key = await self.create(**options)
        await self.step()
        self.assertEqual(self.db.get(key)["status"], "SCRIPT_DRAFTING")
        await self.step()
        return key
