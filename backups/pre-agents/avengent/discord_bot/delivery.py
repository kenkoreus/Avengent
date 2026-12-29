import asyncio
import io
import json

import discord

from avengent.content.quality import enrich
from avengent.content.report import markdown, timestamp
from avengent.content.script import FIELDS
from avengent.domain import InvalidAction
from avengent.logging import log


async def deliver_one(store, send):
    job = await asyncio.to_thread(store.claim)
    if not job:
        return False
    try:
        async with asyncio.timeout(60):
            message = await send(job)
    except Exception as exc:
        log("approval_send_failed", exc, task=job["task_id"], attempt=job["attempts"] + 1)
        message = None
    await asyncio.to_thread(store.finish, job, message.id if message else None)
    return True


def review_package(task_id, version, script):
    try:
        brief = json.loads(script)
        if not isinstance(brief, dict) or not all(k in brief for k in FIELDS):
            raise ValueError
        if "quality" not in brief or "storyboard" not in brief:
            brief = enrich(brief)
        doc = markdown(brief, task_id, version)
    except (ValueError, KeyError, TypeError, IndexError) as exc:
        raise InvalidAction("Chỉ hỗ trợ kịch bản JSON do AVENGENT tạo.") from exc
    q = brief["quality"]
    notes = list(dict.fromkeys(item["code"] for item in q["issues"]))
    summary = (
        f"**{task_id} — Script v{version}** · {q['status']} · {q['score']}/100\n"
        f"Mục tiêu {timestamp(q['target_seconds'])} · Đọc khoảng {timestamp(q['spoken_seconds'])} "
        f"· Dựng {timestamp(q['planned_seconds'])}\n"
        f"{brief['evidence']} · {brief['search']} · {q['cited_hosts']} tên miền\n"
        f"{brief['titles'][0][:200]}\n{brief['hook'][:350]}\n"
        "Đọc báo cáo Markdown và kiểm chứng lời thoại trước khi duyệt."
    )
    if notes:
        summary += "\nCần kiểm tra · " + ", ".join(notes)
    if "improvement" in brief:
        history = brief["improvement"]
        scores = " → ".join(str(n) for n in history["scores"])
        summary += (
            f"\nĐiểm từng bản nháp · {scores} · {history['reason']}"
            f"\nChọn vòng {history['selected_round']} (0 là bản đầu tiên)."
        )
    base = f"{task_id}-v{version}"
    files = [
        discord.File(io.BytesIO(script.encode()), filename=base + ".json"),
        discord.File(io.BytesIO(doc.encode()), filename=base + ".md"),
    ]
    return summary, files
