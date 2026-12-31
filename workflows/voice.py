"""Voice production and optional assisted review without a Discord session."""

import asyncio
import wave
from pathlib import Path

from core.logging import log
from infrastructure.assisted import auto_voice
from workflows.production_graph import render_voice_job


def audio_ok(root, job):
    import audioop

    path = Path(root) / job["task_id"] / "audio" / f"v{job['version']}" / "narration.wav"
    with wave.open(str(path), "rb") as src:
        if (src.getframerate(), src.getnchannels(), src.getsampwidth()) != (48000, 1, 2):
            return False
        if not job["seconds"] or abs(src.getnframes() / 48000 - job["seconds"]) > 0.05:
            return False
        peak = frames = loudest = 0
        while chunk := src.readframes(48000):
            frames += len(chunk) // 2
            peak = max(peak, audioop.max(chunk, 2))
            loudest = max(loudest, audioop.rms(chunk, 2))
        return frames == src.getnframes() and peak < 32767 and loudest > 100


async def generate(store, root):
    job = await asyncio.to_thread(store.claim_voice)
    if not job:
        return False
    try:
        await render_voice_job(store, root, job)
    except asyncio.CancelledError:
        await asyncio.to_thread(store.update_voice, job, release=True, due=0)
        raise
    except Exception as exc:
        log("voice_failed", exc, task=job["task_id"])
        await asyncio.to_thread(
            store.update_voice, job, state="VOICE_FAILED", error=type(exc).__name__, release=True, due=None
        )
    return True


async def production_tick(store, root):
    job = await asyncio.to_thread(store.claim_voice, True, assisted_only=True)
    if not job:
        return await generate(store, root)
    try:
        if await asyncio.to_thread(audio_ok, root, job):
            await asyncio.to_thread(auto_voice, store, job)
            return True
    except Exception as exc:
        log("voice_review_failed", exc, task=job["task_id"])
    # Leave the unapproved recording available for manual Discord delivery.
    await asyncio.to_thread(store.update_voice, job, release=True, due=0, error="REVIEW_REQUIRED")
    return True
