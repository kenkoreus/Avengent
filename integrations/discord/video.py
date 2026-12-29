"""Private local rendering and explicit review."""
import asyncio
from contextlib import ExitStack
import json
from typing import Literal

import discord

from agents.production.editor import binary, render, run
from agents.production.storyboard import save, storyboard
from core.exceptions import InvalidAction
from core.state import now
from integrations.discord.interactions import authorized


def review(args, action, revision, feedback):
    source, board = storyboard(*args)
    base = source.parents[2] / "renders" / source.parent.name / source.name
    path = base / "current.json"
    if not path.exists():
        raise InvalidAction("Cần dựng video cho bản thu hiện tại.")
    state = json.loads(path.read_text(encoding="utf-8"))
    folder = base / state["id"]
    if not (folder / "video.mp4").is_file() or json.loads(
            (folder / "storyboard.json").read_text(encoding="utf-8")) != board:
        raise InvalidAction("Ảnh hoặc bản thu đã thay đổi. Cần dựng lại.")
    if action != "preview":
        if revision != folder.name or state["status"] != "pending":
            raise InvalidAction("Kiểm tra mã bản dựng đang chờ duyệt bằng preview.")
        if action == "revise" and not (feedback or "").strip():
            raise InvalidAction("Nhập nội dung cần sửa vào feedback.")
        state.update(status="approved" if action == "approve" else "revision_requested",
                     feedback=(feedback or "")[:1500], actor=args[2], at=now())
        save(folder / "review.json", state)
        save(path, state)
    return folder, state["status"]


def preview(folder, limit):
    movie = folder / "video.mp4"
    if movie.stat().st_size <= limit:
        return movie
    clip = folder / "preview.mp4"
    if not clip.exists():
        run(folder, binary("ffmpeg"), "-nostdin", "-y", "-loglevel", "error", "-i", "video.mp4",
            "-t", "20", "-vf", "scale=854:480", "-c:v", "libx264", "-preset", "fast",
            "-maxrate", "1200k", "-bufsize", "1800k", "-c:a", "aac", "-b:a", "96k",
            "-movflags", "+faststart", "preview.mp4")
    return clip


def register_video(bot):
    lock = asyncio.Lock()

    @bot.tree.command(name="video", description="Dựng, xem và duyệt MP4 cục bộ", guild=bot.guild)
    async def video(interaction: discord.Interaction, task_id: str,
                    action: Literal["render", "preview", "approve", "revise"],
                    revision: str = None, feedback: str = None, music: bool = False):
        if not await authorized(interaction):
            return
        if not bot.projects or lock.locked():
            raise InvalidAction("Kiểm tra thư mục dự án hoặc chờ tác vụ video hoàn tất.")
        args = bot.store, bot.projects, bot.admin, task_id
        async with lock:
            await interaction.response.defer(ephemeral=True)
            if action == "render":
                track = None
                if music:
                    source, _ = await asyncio.to_thread(storyboard, *args)
                    track = source.parents[2] / "audio" / "music.wav"
                    if not track.is_file():
                        raise InvalidAction("Đặt nhạc có quyền sử dụng tại audio/music.wav của task.")
                folder = await asyncio.to_thread(render, *args, music=track)
                action = "preview"
            folder, status = await asyncio.to_thread(review, args, action, revision, feedback)
            msg = f"{task_id.upper()} · revision `{folder.name}` · {status}"
            with ExitStack() as stack:
                files = []
                if action == "preview":
                    movie = await asyncio.to_thread(preview, folder, interaction.guild.filesize_limit)
                    if movie.name == "preview.mp4":
                        msg += "\nĐoạn đầu tối đa 20 giây. Bản đầy đủ: " + str(
                            (folder / "video.mp4").relative_to(bot.projects))
                    for path in [movie, folder / "voice.srt", folder / "credits.txt"]:
                        files.append(discord.File(path))
                        stack.callback(files[-1].close)
                await interaction.edit_original_response(content=msg, attachments=files)
