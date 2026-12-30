"""Local narration and versioned review for approved scripts."""

import json
import shutil
import wave
from uuid import uuid4

from core.exceptions import InvalidAction
from infrastructure.projects import prepare_project
from services.tts.engine import generate_audio


def narration(script):
    try:
        brief = json.loads(script)
    except ValueError:
        return [script.strip()]
    if not isinstance(brief, dict) or "scenes" not in brief:
        return [script.strip()]
    try:
        lines = [scene["narration"].strip() for scene in brief["scenes"]]
    except (KeyError, TypeError, AttributeError):
        lines = []
    if not lines or not all(lines):
        raise InvalidAction("Cảnh thiếu lời đọc.")
    return lines


def merge(folder, count):
    timeline = []
    frames = 0
    with wave.open(str(folder / "voice.wav"), "wb") as out:
        for index in range(1, count + 1):
            with wave.open(str(folder / f"{index}.wav"), "rb") as source:
                fmt = source.getparams()[:3]
                if index == 1:
                    channels, width, rate = fmt
                    out.setparams(source.getparams())
                if fmt != (channels, width, rate):
                    raise InvalidAction("Định dạng âm thanh khác nhau. Hãy tạo lại toàn bộ.")
                data = source.readframes(source.getnframes())
                if not data or len(data) != source.getnframes() * width * channels:
                    raise InvalidAction("File âm thanh rỗng hoặc hỏng.")
                out.writeframesraw(data)
                start = frames
                frames += source.getnframes()
                timeline.append(dict(scene=index, start=start / rate, end=frames / rate))
    (folder / "timeline.json").write_text(json.dumps(timeline, indent=2), encoding="utf-8")


def voice(store, projects, actor, key, action, scene=None, revision=None):
    task = store.get(key)
    if not task or task["status"] != "SCRIPT_APPROVED":
        raise InvalidAction("Cần duyệt kịch bản trước.")
    key, version = task["task_id"], task["script_version"]
    if store.voice_status(key):
        raise InvalidAction("Dùng /audio-status và nút duyệt của hàng đợi VieNeu.")
    lines = narration(task["script"])
    if scene is not None and not 1 <= scene <= len(lines):
        raise InvalidAction(f"Chọn cảnh từ 1 đến {len(lines)}.")
    root = prepare_project(projects, key) / "audio" / f"v{version}"
    query = "SELECT * FROM voice_reviews WHERE task_id=? AND version=?"
    args = (key, version)
    with store.connection() as db:
        old = db.execute(query, args).fetchone()
    previous = old["revision"] if old else None
    if action != "generate" and not previous:
        raise InvalidAction("Hãy tạo bản đọc bằng generate trước.")
    if action == "preview":
        return root / previous, bool(old["approved"])
    if action not in ("generate", "redo", "approve"):
        raise InvalidAction("Thao tác không hợp lệ.")
    if action == "redo" and scene is None:
        raise InvalidAction("Chọn cảnh cần đọc lại.")
    if previous and revision != previous:
        raise InvalidAction("Dùng preview và nhập mã revision hiện tại.")
    if action == "approve" and scene is not None:
        raise InvalidAction("Chỉ duyệt toàn bộ bản đọc.")
    approving = action == "approve"
    current = previous if approving else uuid4().hex[:12]
    folder = root / current
    if not approving:
        folder.mkdir(parents=True)
    try:
        if approving:
            if not (folder / "voice.wav").is_file():
                raise InvalidAction("Thiếu bản thu. Hãy tạo lại.")
        else:
            for i, text in enumerate(lines, 1):
                path = folder / f"{i}.wav"
                if action == "redo" and i != scene:
                    shutil.copyfile(root / previous / path.name, path)
                else:
                    generate_audio(text, path)
            merge(folder, len(lines))
        with store.connection(True) as db:
            if db.execute("SELECT 1 FROM voice_jobs WHERE task_id=?", (key,)).fetchone():
                raise InvalidAction("Đã có công việc tạo giọng đọc.")
            live = db.execute(query, args).fetchone()
            valid = db.execute(
                "SELECT 1 FROM tasks WHERE task_id=? AND script_version=? AND status='SCRIPT_APPROVED'", args
            ).fetchone()
            if not valid or tuple(live or ()) != tuple(old or ()) or (approving and old["approved"]):
                raise InvalidAction("Bản duyệt đã thay đổi hoặc đã được duyệt.")
            db.execute(
                "INSERT OR REPLACE INTO voice_reviews(task_id,version,revision,approved) VALUES(?,?,?,?)",
                (*args, current, int(approving)),
            )
            store.event(db, key, actor, "voice_" + action, f"v{version}/{current}")
    except Exception:
        if not approving:
            shutil.rmtree(folder, ignore_errors=True)
        raise
    return folder, approving
