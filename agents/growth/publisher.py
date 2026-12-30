"""Explicit, separate authorization for private upload and public release."""

import json
from datetime import datetime, timezone

from core.exceptions import InvalidAction
from core.state import now
from tools.youtube_login import SCOPES, TOKEN


def client():
    if not TOKEN.is_file():
        raise InvalidAction("Chưa đăng nhập YouTube. Chạy python -m tools.youtube_login trên máy bot.")
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build

    credentials = Credentials.from_authorized_user_file(str(TOKEN), SCOPES)
    return build("youtube", "v3", credentials=credentials, static_discovery=True)


def status(store, key):
    with store.connection() as db:
        return db.execute("SELECT * FROM youtube_posts WHERE task_id=?", (key,)).fetchone()


def verified_state(result, video, action, planned):
    actual = result["status"]
    if not video or result.get("id") != video:
        raise ValueError("video mismatch")
    expected = "public" if action == "public" else "private"
    if actual.get("privacyStatus") != expected:
        raise ValueError("visibility mismatch")
    if action == "schedule":
        if datetime.fromisoformat(actual["publishAt"]) != datetime.fromisoformat(planned):
            raise ValueError("schedule mismatch")
        return "scheduled"
    if actual.get("publishAt"):
        raise ValueError("unexpected schedule")
    return expected


def finish(store, actor, key, revision, video, action, state):
    with store.connection(True) as db:
        changed = db.execute(
            "UPDATE youtube_posts SET video_id=?,state=?,updated_at=? WHERE task_id=? "
            "AND revision=? AND state=? AND (video_id IS NULL OR video_id=?)",
            (video, state, now(), key, revision, action + "_pending", video),
        )
        if not changed.rowcount:
            raise InvalidAction("Trạng thái đã thay đổi. Kiểm tra status.")
        store.event(db, key, actor, "youtube_result", f"{video} {state}")
    return status(store, key)


def verify(store, actor, key):
    """Read remote state once. Never retry a write or infer an unknown video ID."""
    post = status(store, key)
    if (
        not post
        or not post["video_id"]
        or post["state"] not in {"upload_pending", "public_pending", "schedule_pending"}
    ):
        raise InvalidAction("Cần yêu cầu đang chờ có ID video. Kiểm tra YouTube Studio.")
    video = post["video_id"]
    action = post["state"].removesuffix("_pending")
    try:
        (item,) = client().videos().list(part="status", id=video).execute(num_retries=0)["items"]
        state = verified_state(item, video, action, post["publish_at"])
    except Exception:
        raise InvalidAction(
            "Chưa xác minh được. Giữ nguyên trạng thái chờ, kiểm tra YouTube Studio."
        ) from None
    return finish(store, actor, key, post["revision"], video, action, state)


def publish(store, actor, key, folder, action, confirm, kids=None, when=None, *, expected_handle=None):
    from googleapiclient.http import MediaIoBaseUpload

    if action not in ("upload", "public", "schedule", "thumbnail"):
        raise InvalidAction("Thao tác không hợp lệ.")
    revision = folder.name
    planned = None
    if action == "schedule":
        try:
            stamp = datetime.fromisoformat(when or "")
            if not stamp.tzinfo or stamp <= datetime.now(timezone.utc):
                raise ValueError
            planned = stamp.astimezone(timezone.utc).isoformat(timespec="seconds")
        except ValueError:
            raise InvalidAction("Nhập thời điểm tương lai có múi giờ, ví dụ 2030-05-01T18:00:00+07:00.")
    if action == "upload":
        if confirm != "PRIVATE-" + revision or kids is None:
            raise InvalidAction("Cần xác nhận PRIVATE-<revision> và chọn kids.")
        if not (folder / "youtube.json").exists():
            raise InvalidAction("Dùng prepare trước.")
        meta = json.loads((folder / "youtube.json").read_text(encoding="utf-8"))
    else:
        post = status(store, key)
        if not post or post["state"] != "private" or post["revision"] != revision:
            raise InvalidAction("Cần bản riêng tư cùng phiên bản.")
        video = post["video_id"]
        if confirm != action.upper() + "-" + video:
            raise InvalidAction("Xác nhận bằng tên thao tác viết hoa, dấu gạch ngang và ID YouTube.")
    api = client()
    if expected_handle is not None:
        channels = api.channels().list(part="snippet", mine=True).execute(num_retries=0)["items"]
        if (
            not expected_handle.startswith("@")
            or len(channels) != 1
            or channels[0]["snippet"].get("customUrl", "").casefold() != expected_handle.casefold()
        ):
            raise InvalidAction("Kênh YouTube không khớp. Kiểm tra tài khoản.")
    with store.connection(True) as db:
        if action == "upload":
            changed = db.execute(
                "INSERT OR IGNORE INTO youtube_posts(task_id,revision,state,updated_at) "
                "VALUES(?,?,'upload_pending',?)",
                (key, revision, now()),
            )
        else:
            changed = db.execute(
                "UPDATE youtube_posts SET state=?,updated_at=?,publish_at=? "
                "WHERE task_id=? AND video_id=? AND state='private'",
                (action + "_pending", now(), planned, key, video),
            )
        if not changed.rowcount:
            raise InvalidAction("Đã có yêu cầu. Kiểm tra status và YouTube Studio.")
        store.event(db, key, actor, "youtube_" + action, revision)
    try:
        if action == "upload":
            body = dict(snippet=meta, status=dict(privacyStatus="private", selfDeclaredMadeForKids=kids))
            with (folder / "video.mp4").open("rb") as stream:
                media = MediaIoBaseUpload(
                    stream, mimetype="video/mp4", chunksize=8 * 1024 * 1024, resumable=True
                )
                result = (
                    api.videos()
                    .insert(part="snippet,status", body=body, notifySubscribers=False, media_body=media)
                    .execute(num_retries=0)
                )
            video = result["id"]
            if not isinstance(video, str) or not video.strip():
                raise ValueError("invalid ID")
            with store.connection(True) as db:
                db.execute(
                    "UPDATE youtube_posts SET video_id=? WHERE task_id=? AND state='upload_pending' AND revision=?",
                    (video, key, revision),
                )
            state = verified_state(result, video, action, planned)
        elif action == "thumbnail":
            with (folder / "thumbnail.jpg").open("rb") as stream:
                media = MediaIoBaseUpload(stream, mimetype="image/jpeg")
                api.thumbnails().set(videoId=video, media_body=media).execute(num_retries=0)
            state = "private"
        else:
            current = api.videos().list(part="status", id=video).execute()["items"][0]["status"]
            if current["privacyStatus"] != "private" or current.get("publishAt"):
                raise InvalidAction("Trạng thái YouTube đã thay đổi.")
            fields = {
                k: current[k]
                for k in (
                    "license",
                    "embeddable",
                    "publicStatsViewable",
                    "selfDeclaredMadeForKids",
                    "containsSyntheticMedia",
                )
                if k in current
            }
            fields["privacyStatus"] = "private" if planned else "public"
            if planned:
                fields["publishAt"] = planned
            result = (
                api.videos().update(part="status", body=dict(id=video, status=fields)).execute(num_retries=0)
            )
            state = verified_state(result, video, action, planned)
    except Exception:
        raise InvalidAction("Chưa xác minh kết quả. Kiểm tra YouTube Studio trước khi xử lý tiếp.") from None
    return finish(store, actor, key, revision, video, action, state)
