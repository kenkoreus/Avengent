import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import Mock, patch

from services.tts.engine import VIENEU_PYTHON, generate_audio


class VoiceTests(unittest.TestCase):
    def test_vieneu_default_and_custom_voice(self):
        def save(cmd, **kwargs):
            self.assertEqual(kwargs["input"], "Tiếng Việt".encode())
            with wave.open(str(cmd[-2]), "wb") as output:
                output.setparams((1, 2, 48000, 0, "NONE", ""))
                output.writeframes(bytes(48000))
            return Mock(returncode=0)

        with (
            tempfile.TemporaryDirectory() as folder,
            patch("subprocess.run", side_effect=save) as run,
            patch("services.tts.engine.VIENEU_PYTHON", VIENEU_PYTHON),
            patch.object(Path, "is_file", return_value=True),
        ):
            target = Path(folder) / "voice.wav"
            self.assertEqual(generate_audio("Tiếng Việt", target), (target, 0.5))
            self.assertEqual(run.call_args.args[0][0], VIENEU_PYTHON)
            self.assertEqual(run.call_args.args[0][-1], "Xuân Vĩnh")
            generate_audio("Tiếng Việt", target, voice="Test")
            self.assertEqual(run.call_args.args[0][-1], "Test")

    def test_failure_keeps_old_audio(self):
        with (
            tempfile.TemporaryDirectory() as folder,
            patch("subprocess.run", return_value=Mock(returncode=11)),
            patch.object(Path, "is_file", return_value=True),
        ):
            target = Path(folder) / "voice.wav"
            target.write_bytes(b"original")
            with self.assertRaises(RuntimeError):
                generate_audio("Hello", target)
            self.assertEqual(target.read_bytes(), b"original")


class BatchTests(unittest.IsolatedAsyncioTestCase):
    async def test_single_worker_and_offline(self):
        import json
        from unittest.mock import AsyncMock

        from services.tts.engine import generate_scenes

        scenes = [dict(text="Một"), dict(text="Hai", voice="Trúc Ly")]

        async def create(*cmd, **options):
            self.assertEqual(options["env"]["HF_HUB_OFFLINE"], "1")
            self.assertNotIn("GEMINI_API_KEY", options["env"])
            stage = Path(cmd[-1])

            async def render(data):
                self.assertEqual(json.loads(data), [dict(text="Một", voice="Xuân Vĩnh"), scenes[1]])
                (stage / "metrics.json").write_text('{"clips":[{},{}]}')

            return Mock(returncode=0, communicate=render)

        with (
            tempfile.TemporaryDirectory() as tmp,
            patch("asyncio.create_subprocess_exec", new_callable=AsyncMock) as spawn,
        ):
            spawn.side_effect = create
            folder = Path(tmp) / "batch"
            report = await generate_scenes(scenes, folder)
            self.assertEqual(len(report["clips"]), 2)
            self.assertTrue((folder / "metrics.json").exists())
            with self.assertRaises(FileExistsError):
                await generate_scenes(scenes, folder)
            spawn.assert_awaited_once()

    async def test_timeout_discards_partial_batch(self):
        import asyncio
        from unittest.mock import AsyncMock

        from services.tts.engine import generate_scenes

        child = Mock(returncode=None, wait=AsyncMock())

        async def hang(data):
            await asyncio.sleep(10)

        child.communicate = hang
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch("asyncio.create_subprocess_exec", new_callable=AsyncMock, return_value=child),
        ):
            folder = Path(tmp) / "batch"
            with self.assertRaises(TimeoutError):
                await generate_scenes([dict(text="Hello", voice="Trúc Ly")], folder, timeout=0.01)
            self.assertFalse(folder.exists())
            child.kill.assert_called_once()
            child.wait.assert_awaited_once()
