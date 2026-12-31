"""One editable production message per assisted task. Script decisions stay in the outbox."""

import asyncio
import json
import time
from contextlib import ExitStack

import discord

from agents.growth import publisher
from agents.production.preview import preview
from agents.production.review import review
from agents.production.selection import select_assets
from agents.production.storyboard import media_slots, storyboard
from core.exceptions import InvalidAction
from core.logging import log
from infrastructure.assisted import STALE, change, get_run, pending, redo_voice
from integrations.discord.interactions import authorized, report
from workflows.assisted import args, current

LABELS = {
    "APPROVED": "Đã duyệt cục bộ",
    "SELECT": "Đang tìm tư liệu",
    "RENDER": "Dựng video",
    "PACKAGE": "Kiểm tra và làm thumbnail",
    "REVIEW": "Chờ duyệt video",
    "CHECK_HD": "Đang kiểm tra HD",
    "PRIVATE": "Riêng tư · HD",
    "FINISHED": "Đã xử lý",
    "CANCELLED": "Đã dừng sản xuất",
    "UPLOADING": "Đang gửi yêu cầu YouTube",
}


def summary(row):
    stage = row["stage"]
    msg = f"🎬 **{row['task_id']}** · Assisted · {row['status']} · Script v{row['script_version']}"
    if row.get("phase") and row["status"] not in ("SCRIPT_APPROVED", "REJECTED", "WAITING_SCRIPT_APPROVAL"):
        msg += f"\n{row['phase']} · {row['reason'] or ''}"
    if row["voice"]:
        msg += f"\nAudio v{row['version']} · {row['voice']} · {row['done']}/{row['total']}"
    if row["visuals"]:
        msg += f"\nHình · {row['visuals']}"
    if stage in LABELS:
        msg += "\n" + LABELS[stage]
    if row["revision"]:
        msg += f" · bản {row['revision']}"
    if row["youtube"]:
        msg += "\nYouTube · " + row["youtube"]
        if row["video_id"]:
            msg += " · <https://youtu.be/" + row["video_id"] + ">"
    if row["paused"]:
        msg += "\n⏸ Tạm dừng khi hoàn tất bước đang chạy."
    if row["error"]:
        msg += " · " + row["error"]
    if row["status"] == "NEW" and not row.get("phase"):
        msg += "\nDùng /status để kiểm tra tiến độ. Nếu AI tắt, dùng /submit-script."
    if row["voice"] == "VOICE_FAILED":
        msg += "\nDùng /voice để thử lại."
    if row["visuals"] == "VISUAL_FAILED":
        msg += "\nDùng /visual generate để thử lại."
    return msg


async def initial(bot, i, key):
    row = await asyncio.to_thread(get_run, bot.store, key)
    msg = await i.edit_original_response(content=summary(row))
    if isinstance(msg.id, int):
        await asyncio.to_thread(change, bot.store, row, message=msg.id, next_edit=0)


def send_request(bot, row, action, params):
    folder, status = current(bot, row)
    key = row["task_id"]
    if action == "upload":
        audience = params["audience"].strip().casefold()
        if audience not in ("có", "không"):
            raise InvalidAction("Chọn Có hoặc Không cho nội dung dành riêng cho trẻ em.")
        if status == "pending":
            review(args(bot, row), "approve", folder.name, None)
        elif status != "approved":
            raise InvalidAction(STALE)
        post = publisher.publish(
            bot.store,
            bot.admin,
            key,
            folder,
            "upload",
            "PRIVATE-" + folder.name,
            kids=audience == "có",
            expected_handle=params["handle"].strip(),
        )
        try:
            publisher.publish(bot.store, bot.admin, key, folder, "thumbnail", "THUMBNAIL-" + post["video_id"])
        except Exception as exc:
            log("thumbnail_failed", exc, task=key)
            return "Kiểm tra thumbnail trong Studio. Không tải lại video."
        return "Đã tải riêng tư."
    if status != "approved" or not row["video_id"] or params["confirm"].strip().upper() != "ĐỒNG Ý":
        raise InvalidAction(STALE)
    publisher.publish(
        bot.store,
        bot.admin,
        key,
        folder,
        action,
        action.upper() + "-" + row["video_id"],
        when=params.get("when"),
    )
    return "YouTube đã xác nhận."


async def publish(bot, row, action, params):
    # Reserve before any remote write. A crash never replays a publication.
    await asyncio.to_thread(change, bot.store, row, stage="UPLOADING", error=None)
    try:
        return await asyncio.to_thread(send_request, bot, row, action, params)
    finally:
        latest = await asyncio.to_thread(get_run, bot.store, row["task_id"])
        await reconcile(bot, latest)


async def reconcile(bot, row):
    remote = row["youtube"]
    stage = {"private": "CHECK_HD", "public": "FINISHED", "scheduled": "FINISHED", None: "REVIEW"}.get(remote)
    if stage:
        await asyncio.to_thread(change, bot.store, row, stage=stage, attempts=0, due=0, error=None)
    else:
        await asyncio.to_thread(
            change,
            bot.store,
            row,
            stage="VERIFY",
            error="Kiểm tra /youtube verify và Studio trước khi tiếp tục.",
        )


async def decision(i, key, generation, action, params):
    if not await authorized(i):
        return
    await i.response.defer(ephemeral=True, thinking=True)
    bot = i.client
    row = await asyncio.to_thread(get_run, bot.store, key)
    if not row or row["generation"] != generation or row["channel"] != i.channel_id:
        raise InvalidAction(STALE)
    if action not in {button.custom_id.rsplit(":", 1)[-1] for button in Controls(row).children}:
        raise InvalidAction(STALE)
    msg = "Đã ghi nhận."
    if action in ("pause", "resume"):
        await asyncio.to_thread(
            change,
            bot.store,
            row,
            paused=int(action == "pause"),
            error=None,
            **({} if row["token"] else dict(due=0, attempts=0)),
        )
    elif action == "cancel":
        if row["token"] or params["confirm"].strip() != "DỪNG":
            raise InvalidAction("Chờ bước hiện tại kết thúc rồi nhập DỪNG.")
        await asyncio.to_thread(change, bot.store, row, stage="CANCELLED")
    elif action == "approve":
        async with bot.render_lock:
            await asyncio.to_thread(review, args(bot, row), "approve", row["revision"], None)
            await asyncio.to_thread(change, bot.store, row, stage="APPROVED")
        msg = "Đã duyệt bản cục bộ. Chưa tải lên YouTube."
    elif action == "voice":
        await asyncio.to_thread(redo_voice, bot.store, row, bot.admin, number(params["scene"]))
    elif action == "edit":
        async with bot.render_lock:
            await asyncio.to_thread(current, bot, row)
            await asyncio.to_thread(
                change,
                bot.store,
                row,
                stage="RENDER",
                revision=None,
                effects=1 - row["effects"],
                attempts=0,
                error=None,
                due=0,
            )
    elif action == "picture":
        if key in bot.visual_active:
            raise InvalidAction("Đang chọn hình.")
        bot.visual_active.add(key)
        try:
            async with bot.render_lock:
                await replace_picture(bot, row, params)
        finally:
            bot.visual_active.discard(key)
    elif action in ("upload", "public", "schedule"):
        async with bot.render_lock:
            msg = await publish(bot, row, action, params)
    else:
        raise InvalidAction(STALE)
    await i.followup.send(msg, ephemeral=True)


def number(text):
    if not text.strip().isdecimal() or len(text.strip()) > 4:
        raise InvalidAction("Nhập số cảnh trên storyboard.")
    return int(text)


async def replace_picture(bot, row, params):
    await asyncio.to_thread(current, bot, row)
    folder, board = await asyncio.to_thread(storyboard, *args(bot, row))
    slots = list(media_slots(board))
    scene, shot = number(params["scene"]), number(params["shot"])
    target = next((s for s in slots if s["scene"] == scene and s["number"] == shot), None)
    term = params["term"].strip()
    if not target or not term:
        raise InvalidAction("Kiểm tra số cảnh, shot và từ khóa.")
    path = folder / f"scene-{target['key']}.json"
    backup = path.with_suffix(".previous")
    if path.exists():
        path.replace(backup)
    try:
        await select_assets(folder, slots, [dict(target, asset=None)], action="auto", query=term)
        if not path.exists():
            raise InvalidAction("Không có ảnh phù hợp. Giữ nguyên bản cũ.")
        await asyncio.to_thread(change, bot.store, row, stage="RENDER", revision=None, due=0, attempts=0)
    except BaseException:
        if backup.exists():
            backup.replace(path)
        raise
    backup.unlink(missing_ok=True)


class Confirm(discord.ui.Modal):
    def __init__(self, row, action, label):
        super().__init__(title=label)
        self.binding = row["task_id"], row["generation"], action
        self.fields = {}

        def add(key, label, default=None):
            self.fields[key] = discord.ui.TextInput(label=label, default=default, max_length=150)
            self.add_item(self.fields[key])

        if action == "upload":
            add("handle", "@kênh nhận video và thumbnail")
            add("audience", "Dành riêng cho trẻ em? Nhập Có hoặc Không")
        elif action in ("schedule", "public"):
            add("confirm", "Nhập ĐỒNG Ý cho video " + row["video_id"])
            if action == "schedule":
                add("when", "Thời gian, ví dụ 2030-01-01T20:00+07:00")
        elif action == "cancel":
            add("confirm", "Nhập DỪNG để hủy phần sản xuất còn lại")
        else:
            add("scene", "Số cảnh, tính từ 1 (gồm cả hook)")
            if action == "picture":
                add("shot", "Shot trong cảnh", "1")
                add("term", "Từ khóa công khai gửi tới Wikimedia Commons")

    async def on_submit(self, i):
        await decision(i, *self.binding, {k: v.value for k, v in self.fields.items()})

    async def on_error(self, i, error):
        await report(i, error)


class Controls(discord.ui.View):
    def __init__(self, row):
        super().__init__(timeout=None)

        def button(action, label, modal=True):
            item = discord.ui.Button(
                label=label,
                custom_id=f"prod:{row['task_id']}:{row['generation']}:{action}",
                style=discord.ButtonStyle.success if action == "upload" else discord.ButtonStyle.secondary,
            )

            async def click(i):
                if modal:
                    if await authorized(i):
                        await i.response.send_modal(Confirm(row, action, label))
                else:
                    await decision(i, row["task_id"], row["generation"], action, {})

            item.callback = click
            self.add_item(item)

        if row["paused"]:
            button("resume", "Tiếp tục", False)
            if not row["token"] and row["stage"] != "CHECK_HD":
                button("cancel", "Dừng sản xuất")
        elif row["stage"] == "APPROVED" and not row["youtube"]:
            button("upload", "Tải riêng tư")
        elif row["stage"] == "REVIEW" and not row["youtube"]:
            button("approve", "Chỉ duyệt bản cục bộ", False)
            button("upload", "Duyệt và tải riêng tư")
            button("voice", "Thu lại cảnh")
            button("picture", "Đổi ảnh cảnh")
            button("edit", ("Tắt" if row["effects"] else "Bật") + " hiệu ứng âm thanh và dựng lại", False)
            button("cancel", "Từ chối")
        elif row["stage"] == "PRIVATE" and row["youtube"] == "private":
            button("public", "Công khai")
            button("schedule", "Lên lịch")
        elif row["stage"] in ("WAIT", "SELECT", "RENDER", "PACKAGE") and row["status"] == "SCRIPT_APPROVED":
            button("pause", "Tạm dừng", False)

    async def on_error(self, i, error, item):
        await report(i, error)


async def restore(bot):
    for row in await asyncio.to_thread(pending, bot.store, True):
        if row["stage"] == "UPLOADING":
            await reconcile(bot, row)
        elif row["message"]:
            view = Controls(row)
            if view.children:
                bot.add_view(view, message_id=row["message"])


def attachments(bot, row):
    folder, status = current(bot, row)
    report_data = json.loads((folder / "quality.json").read_text("utf8"))
    movie = preview(folder, 8_000_000)
    msg = f"\nQA {report_data['score']}/100 · {report_data['quality']} · {report_data['shots']} shot"
    if report_data["warnings"]:
        msg += " · " + ", ".join(report_data["warnings"])
    critic = folder / "critic.json"
    if critic.is_file():
        audit = json.loads(critic.read_text("utf8"))
        msg += f"\nVideo Critic · {len(audit['issues'])} điểm cần xem · CLIP {audit['frames_checked']} khung"
        if audit.get("context_notes"):
            msg += f" · {len(audit['context_notes'])} lưu ý ngữ cảnh"
        for item in audit["issues"][:3]:
            msg += f"\n{item['at']:.2f}s · {item['label']}"
    if movie.name != "video.mp4":
        msg += f"\nBản xem nhanh 480p, video dài lấy 4 đoạn từ đầu đến cuối. Bản đầy đủ ở {(folder / 'video.mp4').relative_to(bot.projects)}"
    msg += "\nKiểm tra nội dung, nguồn, thumbnail và kênh trước khi duyệt."
    if (folder / "review.html").is_file():
        msg += f"\nDuyệt theo cảnh trên máy: {(folder / 'review.html').relative_to(bot.projects)}"
    return msg, [
        movie,
        folder / "thumbnail.jpg",
        folder / "youtube.json",
        folder / "credits.txt",
        folder / "storyboard.json",
        critic,
    ]


async def refresh(bot, row):
    if (
        row["stage"] in ("VERIFY", "REVIEW", "APPROVED", "PRIVATE")
        and row["youtube"]
        and (row["stage"] != "PRIVATE" or row["youtube"] != "private")
        and (row["stage"] != "VERIFY" or row["youtube"] in ("private", "public", "scheduled"))
    ):
        await reconcile(bot, row)
        return
    text = summary(row)
    signature = f"{row['generation']}:{text}"
    if signature == row["displayed"]:
        return
    files = []
    if row["stage"] in ("REVIEW", "APPROVED") and not row["youtube"]:
        try:
            extra, files = await asyncio.to_thread(attachments, bot, row)
            text += extra
        except InvalidAction:
            text += "\nBản dựng đã thay đổi. Kiểm tra bằng /video preview."
    view = Controls(row)
    channel = bot.get_partial_messageable(row["channel"])
    with ExitStack() as stack:
        payload = dict(
            content=text,
            view=view if view.children else None,
            allowed_mentions=discord.AllowedMentions.none(),
        )
        uploads = [
            discord.File(path) for path in files if path.is_file() and path.stat().st_size <= 8_000_000
        ]
        for upload in uploads:
            stack.callback(upload.close)
        if row["message"]:
            try:
                await channel.get_partial_message(row["message"]).edit(**payload, attachments=uploads)
            except discord.NotFound:
                await asyncio.to_thread(change, bot.store, row, message=None, displayed=None)
                return
        else:
            if not view.children:
                payload.pop("view")
            sent = await channel.send(**payload, files=uploads)
            row["message"] = sent.id
    await asyncio.to_thread(change, bot.store, row, message=row["message"], displayed=signature, next_edit=0)


async def watch(bot):
    while not bot.shutdown.is_set():
        try:
            if bot.is_ready():
                for row in await asyncio.to_thread(pending, bot.store):
                    try:
                        await refresh(bot, row)
                    except InvalidAction:
                        continue
                    except Exception as exc:
                        log("dashboard_failed", exc, task=row["task_id"])
                        await asyncio.to_thread(change, bot.store, row, next_edit=time.time() + 25)
        except Exception as exc:
            log("dashboard_loop_failed", exc)
        await asyncio.sleep(4)
