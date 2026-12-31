from unittest.mock import AsyncMock, Mock, patch

from infrastructure.assisted import get_run
from infrastructure.repositories import Store
from integrations.discord.dashboard import Controls
from integrations.discord.delivery import deliver_one
from integrations.discord.voice_worker import voice_tick
from tests.e2e.test_release import synthetic_voice
from tests.support import PipelineFixture
from workflows.assisted import ProductionContext, current, tick
from workflows.production_graph import render_voice_job
from workflows.visual_graph import visual_tick


class AssistedRelease(PipelineFixture):
    @patch("agents.growth.publisher.client", side_effect=AssertionError("No YouTube writes"))
    async def test_default_topic_to_review(self, client):
        root = self.db.path.parent / "projects"
        root.mkdir()
        self.bot.projects = root
        self.db = self.bot.store = Store(self.db.path, "langgraph")
        key = await self.draft()
        await self.step()
        self.assertFalse(await tick(self.bot))
        self.assertIsNone(self.db.claim_voice())
        channel = Mock(send=AsyncMock(return_value=Mock(id=5)))
        self.bot.get_partial_messageable = Mock(return_value=channel)
        await deliver_one(self.db, self.bot.send_approval)
        await channel.send.call_args.kwargs["view"].children[0].callback(self.interaction)
        await self.step()
        await render_voice_job(self.db, root, self.db.claim_voice(), synthetic_voice)
        send = AsyncMock()
        await voice_tick(self.db, root, send)
        for _ in range(2):
            self.assertTrue(await visual_tick(self.db, root, send))
        send.assert_not_awaited()
        self.db = self.bot.store = Store(self.db.path, "langgraph")
        self.db.setup()
        context = ProductionContext(self.db, root, self.bot.admin)
        await tick(context)
        await tick(context)
        row = get_run(self.db, key)
        folder, _ = current(context, row)
        import json

        manifests = [json.loads(p.read_text("utf8")) for p in (root / key).rglob("artifact.json")]
        self.assertEqual({m["kind"] for m in manifests}, {"voice", "storyboard", "video"})
        self.assertEqual(len({m["run_id"] for m in manifests}), 1)
        self.assertTrue(all(m["visibility"] == "private" for m in manifests))
        self.assertEqual(json.loads((folder / "artifact.json").read_text())["version"], row["revision"])
        self.assertEqual(row["stage"], "REVIEW")
        self.assertIn("upload", [b.custom_id.split(":")[-1] for b in Controls(row).children])
        client.assert_not_called()
