"""Private channel reports and reviewable editorial suggestions."""

import math
import time
from datetime import date, datetime, timedelta
from statistics import median
from uuid import uuid4
from zoneinfo import ZoneInfo

from core.exceptions import InvalidAction
from core.state import now
from services.memory.notes import LESSONS, manage
from tools.youtube_login import READ_SCOPES, READ_TOKEN


def fetch(video, start, end):
    if not READ_TOKEN.is_file():
        raise InvalidAction("Chạy python -m tools.youtube_login --analytics để cấp quyền đọc.")
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build

    try:
        creds = Credentials.from_authorized_user_file(str(READ_TOKEN), READ_SCOPES)
        api = build("youtubeAnalytics", "v2", credentials=creds, static_discovery=True)
        report = (
            api.reports()
            .query(
                ids="channel==MINE",
                startDate=start,
                endDate=end,
                filters="video==" + video,
                metrics="views,estimatedMinutesWatched,averageViewPercentage",
            )
            .execute(num_retries=0)
        )
        if not report.get("rows"):
            raise InvalidAction("YouTube chưa trả dữ liệu cho kỳ này. Số liệu cũ được giữ nguyên.")
        if len(report["rows"]) != 1:
            raise InvalidAction("Báo cáo không đúng định dạng. Giữ nguyên dữ liệu cũ.")
        values = dict(zip((h["name"] for h in report["columnHeaders"]), report["rows"][0], strict=True))
        return values["views"], values["estimatedMinutesWatched"], values["averageViewPercentage"]
    except InvalidAction:
        raise
    except Exception:
        raise InvalidAction("Không đọc được Analytics. Kiểm tra quyền, API và kênh YouTube.") from None


def period(days, until):
    today = datetime.now(ZoneInfo("America/Los_Angeles")).date()
    try:
        end = date.fromisoformat(until) if until else today - timedelta(days=1)
        if not 1 <= days <= 365 or end >= today or end.year < 2005:
            raise ValueError
    except ValueError:
        raise InvalidAction("Chọn 1–365 ngày, kết thúc trước hôm nay theo giờ Thái Bình Dương (YYYY-MM-DD).")
    return (end - timedelta(days=days - 1)).isoformat(), end.isoformat()


def pct(value):
    return "chưa có dữ liệu" if value is None else f"{value:.2f}%"


def summary(row):
    origin = "API + CTR Studio" if row["origin"] == "API" and row["ctr"] is not None else row["origin"]
    return (
        f"{row['task_id']} · {origin} · {row['views']} lượt xem · "
        f"{row['minutes']:.1f} phút xem · xem TB {pct(row['retention'])} · CTR {pct(row['ctr'])}"
    )


def suggestion(topic, row, peers):
    if not row["views"]:
        raise InvalidAction("Chưa có lượt xem để đề xuất.")
    others = [p for p in peers if p["task_id"] != row["task_id"] and p["views"]]
    ctrs = [p["ctr"] for p in others if p["ctr"] is not None]
    subject = topic[:110]
    if others and row["retention"] < median(p["retention"] for p in others):
        rule = "hook"
        reason = "Tỷ lệ xem trung bình thấp hơn trung vị các video còn lại. Thử đưa kết quả lên đầu."
        idea = f"{subject} qua một ví dụ thực hành trong 60 giây"
    elif ctrs and row["ctr"] is not None and row["ctr"] < median(ctrs):
        rule = "title"
        reason = "CTR thấp hơn trung vị các video có CTR. Thử tiêu đề nêu vấn đề cụ thể."
        idea = f"Ba lỗi thường gặp khi tìm hiểu {subject} và cách khắc phục"
    elif others:
        rule = "depth"
        reason = "Tỷ lệ xem đạt hoặc vượt trung vị nhóm. Thử một video chuyên sâu."
        idea = f"{subject} trong thực tế — từ nguyên lý đến kết quả"
    else:
        rule = ""
        reason = "Chưa đủ video cùng kỳ để so sánh. Thử một góc tiếp cận mới."
        idea = f"Những câu hỏi thường gặp về {subject}"
    return rule, f"{row['start']} – {row['end']} · {summary(row)}\n{reason}\nĐề xuất: {idea}"


def analytics(
    store,
    guild,
    actor,
    action,
    key="",
    days=28,
    until=None,
    views=None,
    minutes=None,
    retention=None,
    ctr=None,
    confirm=None,
):
    key = key.strip().upper()
    if action == "approve":
        if not confirm:
            raise InvalidAction("Cần mã xác nhận từ suggest.")
        return manage(store, guild, actor, "save", key, days=90, proposal=confirm)
    start, end = period(days, until)
    scope = guild, actor, key
    if action != "compare":
        task = store.get(key)
        if not task or task["creator_id"] != actor or task["status"] != "SCRIPT_APPROVED":
            raise InvalidAction("Chọn task đã duyệt của bạn.")
    if action == "sync":
        with store.connection() as db:
            post = db.execute("SELECT video_id FROM youtube_posts WHERE task_id=?", (key,)).fetchone()
        if not post or not post[0]:
            raise InvalidAction("Task chưa có ID YouTube. Dùng record để nhập số liệu Studio.")
        views, minutes, retention = fetch(post[0], start, end)
    if action in ("record", "sync"):
        stats = views, minutes, retention
        if (
            type(views) is not int
            or views >= 2**63
            or any(type(v) not in (int, float) or not 0 <= v < math.inf for v in stats)
            or ctr is not None
            and (type(ctr) not in (int, float) or not 0 <= ctr <= 100)
        ):
            raise InvalidAction("Nhập views, minutes, retention không âm và CTR từ 0 đến 100 nếu có.")
        with store.connection(True) as db:
            db.execute(
                """INSERT INTO performance VALUES(?,?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(guild,owner,task_id,start,end) DO UPDATE SET
                views=excluded.views,minutes=excluded.minutes,retention=excluded.retention,
                ctr=COALESCE(excluded.ctr, performance.ctr),origin=excluded.origin,recorded=excluded.recorded""",
                (
                    *scope,
                    start,
                    end,
                    views,
                    minutes,
                    retention,
                    ctr,
                    "API" if action == "sync" else "Studio",
                    now(),
                ),
            )
            db.execute("DELETE FROM growth_proposals WHERE guild=? AND owner=?", (guild, actor))
    elif action not in ("compare", "report", "suggest"):
        raise InvalidAction("Thao tác không hợp lệ.")
    with store.connection(action == "suggest") as db:
        rows = db.execute(
            """SELECT * FROM performance WHERE guild=? AND owner=? AND start=? AND end=?
                           ORDER BY minutes DESC,views DESC,task_id""",
            (guild, actor, start, end),
        ).fetchall()
        header = f"{start} – {end} · Giờ Thái Bình Dương"
        if action == "compare" and rows:
            return (
                header
                + f" · Top {min(len(rows), 8)}/{len(rows)} theo phút xem\n"
                + "\n".join(summary(r) for r in rows[:8])
            )
        row = next((r for r in rows if r["task_id"] == key), None)
        if not row:
            raise InvalidAction(f"Chưa có dữ liệu kỳ {start} – {end}. Dùng sync hoặc record.")
        if action != "suggest":
            return header + "\n" + summary(row)
        rule, note = suggestion(task["topic"], row, rows)
        code = uuid4().hex[:12]
        db.execute(
            "INSERT OR REPLACE INTO growth_proposals VALUES(?,?,?,?,?,?)",
            (*scope, code, note, int(time.time()) + 86400),
        )
        db.execute("DELETE FROM growth_lessons WHERE guild=? AND owner=? AND task_id=? AND approved=0", scope)
        if rule:
            db.execute(
                "INSERT INTO growth_lessons(guild,owner,task_id,code,rule) VALUES(?,?,?,?,?)",
                (*scope, code, rule),
            )
            note += f"\nGợi ý cho learn_from sau khi duyệt: {LESSONS[rule]}"
        return f"{note}\nDùng approve với confirm `{code}` trong 24 giờ để lưu vào /memory trong 90 ngày."
