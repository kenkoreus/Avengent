import hashlib
import json
import re
from threading import RLock

from agents.production.storyboard import save, storyboard
from core.exceptions import InvalidAction
from core.state import now

# Serialize local read/check/write decisions across adapters in this process.
_DECISION_LOCK = RLock()


def review(args, action, revision, feedback):
    if action not in {"preview", "approve", "revise", "restore"}:
        raise InvalidAction("Unknown review action")
    with _DECISION_LOCK:
        return _review(args, action, revision, feedback)


def _review(args, action, revision, feedback):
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
    if action == "restore":
        return restore_original(args, board, path, state, revision)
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


def restore_original(args, board, path, state, revision):
    """Only undo a pending critic selection. Both revisions remain available."""
    store, _, actor, key = args
    key = key.upper()
    if not re.fullmatch(r"[a-f0-9]{12}", revision or "") or state["status"] != "pending":
        raise InvalidAction("Cần mã bản thử đang chờ duyệt.")
    # An interrupted pointer write can be retried with the same trial ID.
    retry = state.get("restored_from") == revision
    if not retry and (state["id"] != revision or not state.get("critic_revision")):
        raise InvalidAction("Bản thử đã thay đổi.")
    trial = path.parent / revision
    record = json.loads((trial / "repair.json").read_text("utf8"))
    original = record.get("original")
    if (
        record.get("result") != "selected"
        or record.get("trial") != revision
        or not re.fullmatch(r"[a-f0-9]{12}", original or "")
        or original == revision
    ):
        raise InvalidAction("Không xác định được bản gốc.")
    folder = path.parent / original
    if (
        folder.is_symlink()
        or folder.is_junction()
        or (folder / "review.json").exists()
        or not (folder / "video.mp4").is_file()
        or json.loads((folder / "repair.json").read_text("utf8")) != record
        or json.loads((folder / "storyboard.json").read_text("utf8")) != board
    ):
        raise InvalidAction("Bản gốc không còn khớp.")
    with store.connection(True) as db:
        row = db.execute("SELECT * FROM assisted_runs WHERE task_id=?", (key,)).fetchone()
        if db.execute("SELECT 1 FROM youtube_posts WHERE task_id=?", (key,)).fetchone():
            raise InvalidAction("Video đã có giao dịch YouTube.")
        if row:
            if row["stage"] != "REVIEW" or row["revision"] != revision or row["token"] or row["paused"]:
                raise InvalidAction("Bản dựng không còn chờ duyệt.")
            db.execute(
                """UPDATE assisted_runs SET revision=?,stage='PACKAGE',generation=generation+1,
                       due=0,attempts=0,displayed=NULL,error=NULL WHERE task_id=?""",
                (original, key),
            )
        elif retry:
            raise InvalidAction("Đã khôi phục.")
        if json.loads(path.read_text("utf8")) != state:
            raise InvalidAction("Bản dựng đã thay đổi.")
        store.event(db, key, actor, "restore_render", revision + " -> " + original)
        save(path, dict(id=original, status="pending", restored_from=revision, actor=actor, at=now()))
    return folder, "pending"
