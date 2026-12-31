import asyncio
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from agents.production.artifacts import AGENT_ID
from core.config import worker_mode
from core.registry import Agent, Registry
from core.runtime import production_lock
from infrastructure.assisted import get_run
from integrations.discord.voice_worker import voice_tick
from tests.integration.test_assisted import audio
from tools.worker import configure
from workflows.visual_graph import visual_tick


class ExternalWorker(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.env = dict(
            DATABASE_PATH=str(self.root / "test.sqlite3"), DISCORD_ADMIN_ID="1", WORKFLOW_ENGINE="legacy"
        )
        context, _ = configure(self.env, self.root)
        self.store = context.store
        self.store.setup()

    def queue(self, assisted=True):
        key = self.store.create(1, "Forest", "", channel=3, assisted=assisted)
        self.store.submit(key, 1, "Forest and river", 3)
        self.store.decide(key, 1, 1, "approve", voice=True)
        return key

    def reopen(self):
        return configure(self.env, self.root)[1].worker(AGENT_ID)

    @patch("workflows.production_graph.generate_scenes", side_effect=audio)
    async def test_restart_and_separate_delivery(self, tts):
        key = self.queue()
        send = AsyncMock()
        self.assertFalse(await voice_tick(self.store, self.root, send, delivery_only=True))
        self.assertEqual(await self.reopen().tick(), "voice")
        self.assertFalse(await voice_tick(self.store, self.root, send, delivery_only=True))
        self.assertEqual(await self.reopen().tick(), "voice")
        self.assertEqual(get_run(self.store, key)["voice"], "VOICE_APPROVED")
        self.assertFalse(await visual_tick(self.store, self.root, send, delivery_only=True))
        self.assertEqual(await self.reopen().tick(), "visual")
        self.assertFalse(await visual_tick(self.store, self.root, send, delivery_only=True))
        self.assertEqual(await self.reopen().tick(), "visual")
        self.assertEqual(get_run(self.store, key)["visuals"], "VISUAL_READY")
        tts.assert_awaited_once()
        send.assert_not_awaited()

    @patch("workflows.production_graph.generate_scenes", side_effect=audio)
    async def test_manual_waits_for_discord(self, tts):
        key = self.queue(False)
        self.assertEqual(await self.reopen().tick(), "voice")
        self.assertIsNone(await self.reopen().tick())
        self.assertEqual(self.store.voice_status(key)["state"], "WAITING_VOICE_APPROVAL")
        send = AsyncMock()
        send.return_value.id = 77
        self.assertTrue(await voice_tick(self.store, self.root, send, delivery_only=True))
        self.assertFalse(await voice_tick(self.store, self.root, send, delivery_only=True))
        send.assert_awaited_once()
        tts.assert_awaited_once()

    @patch("workflows.production_graph.generate_scenes", side_effect=audio)
    async def test_failed_audio_review_waits(self, tts):
        key = self.queue()
        await self.reopen().tick()
        with patch("workflows.voice.audio_ok", return_value=False):
            await self.reopen().tick()
        self.assertIsNone(await self.reopen().tick())
        self.assertEqual(get_run(self.store, key)["voice"], "WAITING_VOICE_APPROVAL")
        send = AsyncMock()
        send.return_value.id = 88
        self.assertTrue(await voice_tick(self.store, self.root, send, delivery_only=True))
        send.assert_awaited_once()
        self.assertEqual(get_run(self.store, key)["voice"], "WAITING_VOICE_APPROVAL")
        self.assertIsNone(self.store.claim_visual())

    async def test_registry_fairness_isolation_and_stop(self):
        first, second, other = [AsyncMock(return_value=True) for _ in range(3)]
        a = Agent("a", "A", (("one", first), ("two", second)))
        b = Agent("b", "B", (("other", other),))
        agents = Registry(a, b)
        with self.assertRaises(ValueError):
            Registry(a, a)
        with self.assertRaises(ValueError):
            agents.worker("unknown")
        worker = agents.worker("a")
        self.assertIs(worker, agents.worker("a"))
        self.assertEqual(await worker.tick(), "one")
        self.assertEqual(await worker.tick(), "two")
        stop = asyncio.Event()
        stop.set()
        await worker.run(stop)
        first.assert_awaited_once()
        other.assert_not_awaited()

    async def test_running_step_drains_on_stop(self):
        entered = asyncio.Event()
        finish = asyncio.Event()
        stop = asyncio.Event()

        async def step():
            entered.set()
            await finish.wait()
            return True

        worker = Registry(Agent("report", "Reports", (("build", step),))).worker("report")
        task = asyncio.create_task(worker.run(stop))
        await asyncio.wait_for(entered.wait(), 2)
        stop.set()
        self.assertFalse(task.done())
        finish.set()
        await asyncio.wait_for(task, 2)

    def test_process_lock_and_mode(self):
        self.assertEqual(worker_mode({}), "embedded")
        with self.assertRaises(ValueError):
            worker_mode(dict(WORKER_MODE="both"))
        with production_lock(self.store.path):
            with self.assertRaises(OSError), production_lock(self.store.path):
                self.fail("second producer acquired lock")
        with production_lock(self.store.path):
            pass

    def test_cli_no_discord_or_credentials(self):
        # Avoid loading a developer's .env or running against live data.
        program = """
import sys
from pathlib import Path
from tools import worker
worker.ENV_FILE=Path(sys.argv.pop()).parent/'no-env'
assert 'discord' not in sys.modules
raise SystemExit(worker.main())
"""
        env = {
            key: value
            for key, value in os.environ.items()
            if key in {"SystemRoot", "SYSTEMROOT", "TEMP", "TMP", "PATH", "HOME", "USERPROFILE"}
        }
        projects = self.store.path.parent / "isolated-projects"
        projects.mkdir()
        env.update(
            self.env, AI_ENABLED="false", WORKER_MODE="external", PROJECTS_PATH=str(projects.resolve())
        )

        def cli(*args):
            return subprocess.run(
                [sys.executable, "-B", "-c", program, *args, str(self.store.path)],
                env=env,
                capture_output=True,
                text=True,
                timeout=60,
            )

        check = cli("check")
        self.assertEqual(check.returncode, 0, check.stderr)
        self.assertTrue(json.loads(check.stdout)["database_exists"])
        with production_lock(self.store.path):
            self.assertNotEqual(cli("once").returncode, 0)
        result = cli("once")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("idle", result.stderr)
        env["WORKER_MODE"] = "embedded"
        self.assertNotEqual(cli("once").returncode, 0)
