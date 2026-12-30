"""Local admin-curated notes. Only opted-in editorial preferences may enter prompts."""

import re
import time
import unicodedata

from core.exceptions import InvalidAction


def normalize(text):
    return " ".join(re.findall(r"\w+", unicodedata.normalize("NFKC", text).casefold()))


LESSONS = {
    "hook": "Mở đầu bằng kết quả có căn cứ rồi minh họa bằng một ví dụ ngắn.",
    "title": "Thử tiêu đề nêu một vấn đề cụ thể của người xem.",
    "depth": "Giải thích sâu hơn bằng ví dụ thực tế có căn cứ.",
}


def approved_lesson(store, guild, owner, key):
    with store.connection() as db:
        row = db.execute(
            """SELECT l.code,l.rule FROM growth_lessons l JOIN channel_memory m
            ON m.guild=l.guild AND m.owner=l.owner AND m.key=l.task_id
            WHERE l.guild=? AND l.owner=? AND l.task_id=? AND l.approved=1 AND m.expires>?""",
            (guild, owner, key, int(time.time())),
        ).fetchone()
    if row and row["rule"] in LESSONS:
        return row["code"], LESSONS[row["rule"]]


def lesson_option(store, guild, owner, key):
    key = key.strip().upper()
    lesson = approved_lesson(store, guild, owner, key)
    if not lesson:
        raise InvalidAction("Chưa có bài học so sánh còn hiệu lực. Dùng /analytics suggest và approve trước.")
    return dict(guild=guild, key=key, code=lesson[0])


def preferences(store, job):
    options = job["options"]
    result = {}
    guild = options.get("memory_guild")
    if guild:
        with store.connection() as db:
            result.update(
                db.execute(
                    """SELECT key,note FROM channel_memory WHERE guild=? AND owner=?
                AND key IN ('PROFILE','STYLE') AND expires>?""",
                    (guild, job["creator_id"], int(time.time())),
                )
            )
    if ref := options.get("lesson"):
        lesson = approved_lesson(store, ref["guild"], job["creator_id"], ref["key"])
        if lesson and lesson[0] == ref["code"]:
            result["LESSON"] = lesson[1]
    return result


def purge(store):
    with store.connection(True) as db:
        db.execute("DELETE FROM channel_memory WHERE expires<=?", (int(time.time()),))


def lookup(store, guild, owner, query="", *, duplicate=False):
    query = normalize(query)
    with store.connection() as db:
        rows = db.execute(
            """SELECT key,topic,version,note,expires FROM channel_memory
            WHERE guild=? AND owner=? AND expires>? ORDER BY expires DESC,rowid DESC""",
            (guild, owner, int(time.time())),
        )
        matches = []
        for row in rows:
            if duplicate:
                if not query or not row["version"] or normalize(row["topic"]) != query:
                    continue
            elif query not in normalize(" ".join((row["key"], row["topic"], row["note"]))):
                continue
            matches.append(dict(row))
            if len(matches) == 5:
                break
        return matches


def manage(store, guild, owner, action, key="", note="", days=30, *, proposal=None):
    key = key.strip().upper()
    note = note.strip()
    if action == "search":
        rows = lookup(store, guild, owner, key)
        return (
            "\n".join(
                f"{r['key']} · {r['topic'][:90]} · v{r['version']} · <t:{r['expires']}:d>" for r in rows
            )
            or "Không có kết quả."
        )
    if key not in ("PROFILE", "STYLE") and not re.fullmatch("AVG-[A-F0-9]{8}", key):
        raise InvalidAction("Nhập PROFILE, STYLE hoặc mã task đã duyệt.")
    now = int(time.time())
    scope = (guild, owner, key)
    with store.connection(True) as db:
        db.execute("DELETE FROM channel_memory WHERE expires<=?", (now,))
        row = db.execute("SELECT * FROM channel_memory WHERE guild=? AND owner=? AND key=?", scope).fetchone()
        if action == "save":
            if proposal is not None:
                draft = db.execute(
                    "SELECT note FROM growth_proposals WHERE guild=? AND owner=? AND task_id=? "
                    "AND code=? AND expires>?",
                    (*scope, proposal, now),
                ).fetchone()
                if not draft:
                    raise InvalidAction("Đề xuất đã cũ. Dùng suggest để xem lại.")
                note = draft["note"]
                if row:
                    note = row["note"] + "\n" + note
                if len(note) > 800:
                    raise InvalidAction("Không đủ chỗ. Rút gọn ghi chú hiện tại bằng /memory trước.")
                db.execute(
                    """UPDATE OR REPLACE growth_lessons SET approved=1
                    WHERE guild=? AND owner=? AND task_id=? AND approved=0 AND code=?""",
                    (*scope, proposal),
                )
                db.execute("DELETE FROM growth_proposals WHERE guild=? AND owner=? AND task_id=?", scope)
                store.event(db, key, owner, "analytics_approved", proposal)
            if not 1 <= days <= 90 or not 1 <= len(note) <= 800:
                raise InvalidAction("Ghi chú 1–800 ký tự, lưu 1–90 ngày.")
            topic, version = key, 0
            if key.startswith("AVG-"):
                task = db.execute(
                    """SELECT topic,script_version FROM tasks WHERE task_id=? AND creator_id=?
                    AND status='SCRIPT_APPROVED' AND script_version>0""",
                    (key, owner),
                ).fetchone()
                if not task:
                    raise InvalidAction("Chỉ lưu task đã duyệt của bạn.")
                topic, version = task
            if (
                not row
                and db.execute(
                    "SELECT count(*) FROM channel_memory WHERE guild=? AND owner=?", (guild, owner)
                ).fetchone()[0]
                >= 200
            ):
                raise InvalidAction("Đã đủ 200 mục. Hãy xóa ghi chú cũ.")
            db.execute(
                """INSERT INTO channel_memory(guild,owner,key,topic,version,note,expires)
                VALUES(?,?,?,?,?,?,?) ON CONFLICT(guild,owner,key) DO UPDATE SET
                topic=excluded.topic,version=excluded.version,note=excluded.note,expires=excluded.expires""",
                (*scope, topic, version, note, now + days * 86400),
            )
            if proposal is None:
                db.execute(
                    "DELETE FROM growth_lessons WHERE guild=? AND owner=? AND task_id=? AND approved=1", scope
                )
            return f"Đã lưu {key} trong {days} ngày."
        if not row:
            return "Không tìm thấy mục này."
        if action == "delete":
            db.execute("DELETE FROM channel_memory WHERE guild=? AND owner=? AND key=?", scope)
            return f"Đã xóa {key} khỏi bộ nhớ."
        if action == "view":
            return f"{key} · {row['topic'][:180]} · v{row['version']} · <t:{row['expires']}:d>\n{row['note']}"
        raise InvalidAction("Thao tác không hợp lệ.")
