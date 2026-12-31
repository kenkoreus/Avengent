"""Synchronous speech adapter. Call via asyncio.to_thread from async workflows."""

import os
import subprocess
import tempfile
import wave
from pathlib import Path

from core.config import ROOT
from core.runtime import interpreter

DEFAULT_MODEL = "pnnbao-ump/VieNeu-TTS-v3-Turbo"
DEFAULT_VOICE = "Xuân Vĩnh"
VIENEU_PYTHON = interpreter(ROOT, ".venv-tts")


def get_audio_duration(file_path):
    with wave.open(str(file_path), "rb") as wf:
        duration = wf.getnframes() / wf.getframerate()
        if duration <= 0:
            raise ValueError("Empty audio")
        return duration


def generate_audio(text, output_path, *, voice=None):
    """Render speech locally with VieNeu."""
    if not text.strip():
        raise ValueError("Empty narration")
    target = Path(output_path).resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as folder:
        tmp = Path(folder) / "speech.wav"
        if not VIENEU_PYTHON.is_file():
            raise FileNotFoundError("Install requirements-tts.txt in .venv-tts")
        cmd = [
            VIENEU_PYTHON,
            "-I",
            Path(__file__).with_name("vieneu_worker.py"),
            tmp,
            voice or DEFAULT_VOICE,
        ]
        env = {k: v for k, v in os.environ.items() if not k.startswith(("DISCORD_", "GEMINI_", "GOOGLE_"))}
        env.update(
            HF_HUB_DISABLE_XET="1",
            HF_HUB_DOWNLOAD_TIMEOUT="90",
            HF_HUB_DISABLE_TELEMETRY="1",
            HF_HUB_DISABLE_IMPLICIT_TOKEN="1",
        )
        result = subprocess.run(
            cmd,
            input=text.encode("utf-8"),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            env=env,
            timeout=900,
        )
        if result.returncode:
            raise RuntimeError(f"TTS failed (exit {result.returncode})")
        duration = get_audio_duration(tmp)
        tmp.replace(target)
    return output_path, duration


async def generate_scenes(items, output_dir, *, timeout=1800, checkpoint_dir=None):
    """Synthesize one video offline. Publish a fresh folder only after every clip succeeds."""
    import asyncio
    import json

    items = [dict(item, voice=item.get("voice") or DEFAULT_VOICE) for item in items]
    if not items or any(not item["text"].strip() or not item["voice"].strip() for item in items):
        raise ValueError("Every scene needs text and a voice")
    folder = Path(output_dir).resolve()
    if folder.exists():
        raise FileExistsError(folder)
    folder.parent.mkdir(parents=True, exist_ok=True)
    env = {k: v for k, v in os.environ.items() if not k.startswith(("GEMINI_", "GOOGLE_", "DISCORD_"))}
    env.update(HF_HUB_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1", HF_HUB_DISABLE_IMPLICIT_TOKEN="1")
    with tempfile.TemporaryDirectory(dir=folder.parent) as tmp:
        stage = Path(tmp) / "clips"
        stage.mkdir()
        child = await asyncio.create_subprocess_exec(
            str(VIENEU_PYTHON),
            "-I",
            str(Path(__file__).with_name("batch_worker.py")),
            str(stage),
            *([str(checkpoint_dir)] if checkpoint_dir else []),
            stdin=asyncio.subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            env=env,
        )
        try:
            async with asyncio.timeout(timeout):
                await child.communicate(json.dumps(items).encode())
        finally:
            if child.returncode is None:
                try:
                    child.kill()
                except ProcessLookupError:
                    pass
                await child.wait()
        if child.returncode:
            raise RuntimeError(f"VieNeu batch exited with code {child.returncode}")
        report = json.loads((stage / "metrics.json").read_text(encoding="utf8"))
        if len(report["clips"]) != len(items):
            raise RuntimeError("Incomplete voice batch")
        stage.rename(folder)
        return report
