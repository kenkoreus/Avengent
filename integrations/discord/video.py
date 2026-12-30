"""Private local rendering and explicit review."""

import asyncio
import hashlib
import json
from contextlib import ExitStack
from typing import Literal

import discord

from agents.production.editor import render
from agents.production.preview import preview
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
    expected = folder / ("input-board.json" if state.get("critic_revision") else "storyboard.json")
    if (
        not (folder / "video.mp4").is_file()
        or (
            state.get("critic_revision")
            and hashlib.sha256((folder / "storyboard.json").read_bytes()).hexdigest()
            != state["critic_revision"]
        )
        or json.loads(expected.read_text(encoding="utf-8")) != board
    ):
        raise InvalidAction("Ảnh hoặc bản thu đã thay đổi. Cần dựng lại.")
    if action != "preview":
        if revision != folder.name or state["status"] != "pending":
            raise InvalidAction("Kiểm tra mã bản dựng đang chờ duyệt bằng preview.")
        if action == "revise" and not (feedback or "").strip():
            raise InvalidAction("Nhập nội dung cần sửa vào feedback.")
        state.update(
            status="approved" if action == "approve" else "revision_requested",
            feedback=(feedback or "")[:1500],
            actor=args[2],
            at=now(),
        )
        save(folder / "review.json", state)
        save(path, state)
    return folder, state["status"]


def register_video(bot):
    lock = bot.render_lock = asyncio.Lock()

    @bot.tree.command(name="video", description="Dựng, xem và duyệt MP4 cục bộ", guild=bot.guild)
    @discord.app_commands.describe(
        textless="Bỏ chữ trang trí và tiêu đề trên hình. Mặc định bật.",
        burn_captions="Hiện phụ đề theo lời thoại trên video. Mặc định bật.",
    )
    async def video(
        interaction: discord.Interaction,
        task_id: str,
        action: Literal["render", "preview", "approve", "revise"],
        revision: str = None,
        feedback: str = None,
        music: bool = False,
        highlight: bool = True,
        word_sync: bool = False,
        effects: bool = False,
        textless: bool = True,
        burn_captions: bool = True,
    ):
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
                folder = await asyncio.to_thread(
                    render,
                    *args,
                    music=track,
                    highlight=highlight,
                    word_sync=word_sync,
                    effects=effects,
                    textless=textless,
                    burn_captions=burn_captions,
                )
                action = "preview"
            folder, status = await asyncio.to_thread(review, args, action, revision, feedback)
            msg = f"{task_id.upper()} · revision `{folder.name}` · {status}"
            with ExitStack() as stack:
                files = []
                if action == "preview":
                    movie = await asyncio.to_thread(preview, folder, interaction.guild.filesize_limit)
                    if movie.name != "video.mp4":
                        msg += (
                            "\nBản xem nhanh 480p, video dài lấy 4 đoạn từ đầu đến cuối. Bản đầy đủ: "
                            + str((folder / "video.mp4").relative_to(bot.projects))
                        )
                    attachments = [movie, folder / "voice.srt", folder / "credits.txt"]
                    if (folder / "voice.ass").is_file():
                        attachments.append(folder / "voice.ass")
                    qa = folder / "quality.json"
                    if qa.is_file():
                        report = json.loads(await asyncio.to_thread(qa.read_text, encoding="utf8"))
                        msg += f"\nKỹ thuật {report['score']}/100 · {report['quality']} · {report['shots']} shot · Kiểm tra trước khi duyệt."
                        if media := report.get("media"):
                            msg += f"\nTư liệu · {media['video']} clip · {media['photo']} ảnh · {media['graphic']} đồ họa"
                            if media["graphic"]:
                                msg += " · Dùng /visual direct trước khi dựng lại để tìm tư liệu."
                        if report.get("burn_captions") is False:
                            msg += "\nPhụ đề rời, không in lên video."
                        if sync := report.get("word_sync"):
                            msg += f"\nWhisper · {sync['matched']}/{sync['total']} đoạn căn theo giọng · {sync['status']}"
                            if sync.get("grouped"):
                                msg += f" · {sync['grouped']} đoạn có cặp từ đọc nhanh"
                            if sync["matched"] < sync["total"]:
                                msg += " · Câu còn lại nhấn theo cụm ước tính."
                        elif (folder / "voice.ass").is_file():
                            msg += "\nNhấn cụm từ theo nhịp đọc ước tính."
                        attachments.append(qa)
                    for path in attachments:
                        files.append(discord.File(path))
                        stack.callback(files[-1].close)
                await interaction.edit_original_response(content=msg, attachments=files)
