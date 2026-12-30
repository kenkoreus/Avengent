"""Durable voice rendering and independent Discord retries."""

import asyncio
import io
import time
import wave
from pathlib import Path

import discord

from core.logging import log
from integrations.discord.voice_approval import VoiceApprovalView
from workflows.production_graph import render_voice_job
from workflows.visual_graph import visual_tick


def package(root, job, part=1):
    folder = Path(root) / job["task_id"] / "audio" / f"v{job['version']}"
    wav = folder / "narration.wav"
    summary = f"**{job['task_id']} · Audio v{job['version']}** · Xuân Vĩnh · {job['seconds']:.1f}s"
    if part < 1 or (part - 1) * 60 >= job["seconds"]:
        from core.exceptions import InvalidAction

        raise InvalidAction("Phần audio không tồn tại.")
    if part > 1 or wav.stat().st_size > 8_000_000:
        summary += f" · Phần {part}/{int((job['seconds'] - 0.000001) // 60) + 1}. Dùng /voice với part để nghe từng phút."
        buf = io.BytesIO()
        with wave.open(str(wav), "rb") as src, wave.open(buf, "wb") as dst:
            src.setpos((part - 1) * 48000 * 60)
            dst.setparams(src.getparams())
            dst.writeframes(src.readframes(48000 * 60))
        buf.seek(0)
        wav = buf
    return summary, [
        discord.File(wav, filename=f"{job['task_id']}_v{job['version']}.wav"),
        discord.File(folder / "timeline.json"),
    ]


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


async def voice_tick(store, root, send):
    job = await asyncio.to_thread(store.claim_voice, True)
    if job:
        try:
            from infrastructure.assisted import auto_voice, get_run

            run = await asyncio.to_thread(get_run, store, job["task_id"])
            if run and run["stage"] == "WAIT" and await asyncio.to_thread(audio_ok, root, job):
                await asyncio.to_thread(auto_voice, store, job)
                return True
            async with asyncio.timeout(75):
                message = await send(job)
        except Exception as exc:
            log("voice_delivery_failed", exc, task=job["task_id"])
            await asyncio.to_thread(
                store.update_voice,
                job,
                release=True,
                due=time.time() + min(300, 10 * 2 ** min(job["attempts"], 5)),
                attempts=job["attempts"] + 1,
                error=type(exc).__name__,
            )
        else:
            await asyncio.to_thread(
                store.update_voice, job, release=True, message_id=message.id, due=None, error=None
            )
        return True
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


class VoiceWorker:
    def __init__(self, store, root, client):
        self.store, self.root, self.client = store, Path(root), client

    async def send(self, job):
        summary, files = await asyncio.to_thread(package, self.root, job)
        try:
            channel = self.client.get_partial_messageable(job["channel"])
            return await channel.send(
                summary,
                files=files,
                view=VoiceApprovalView(job["task_id"], job["version"]),
                allowed_mentions=discord.AllowedMentions.none(),
            )
        finally:
            for file in files:
                file.close()

    async def send_visual(self, job, folder):
        from contextlib import ExitStack, closing

        with ExitStack() as stack:
            files = [
                stack.enter_context(closing(discord.File(folder / name)))
                for name in ("preview.jpg", "motion.webp", "storyboard.json")
            ]
            channel = self.client.get_partial_messageable(job["channel"])
            return await channel.send(
                f"**{job['task_id']} · Hình theo audio v{job['version']}** · Xem trước tối đa 12 khung hình và bản chuyển tiếp minh họa. Xem storyboard.json để kiểm tra nguồn và thời gian.",
                files=files,
                allowed_mentions=discord.AllowedMentions.none(),
            )

    async def run(self):
        while not self.client.shutdown.is_set():
            try:
                if self.client.is_ready() and await visual_tick(self.store, self.root, self.send_visual):
                    continue
                if self.client.is_ready() and await voice_tick(self.store, self.root, self.send):
                    continue
            except Exception as exc:
                log("voice_worker_failed", exc)
            await asyncio.sleep(2)
