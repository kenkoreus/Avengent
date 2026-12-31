"""Time-coded offline review. Relative visual similarity is advisory only."""

import math
import re
from collections import Counter

from agents.production.perception import audit, graphic_audit
from agents.production.shot_review import captions
from agents.production.storyboard import media_slots, save
from services.media.captions import timestamp
from services.media.metrics import cadence_events

LABELS = {
    "stutter": "Nhiều nhịp khựng ngắn trong cùng cảnh",
    "motion_pulse": "Chuyển động tăng đột ngột nhiều lần",
    "caption_invalid": "Không đọc được phụ đề hoặc mốc thời gian chồng nhau",
    "caption_text": "Phụ đề khác lời thoại trong kịch bản",
    "caption_timing": "Kiểm tra khoảng trống hoặc lệch mốc phụ đề",
    "caption_visual": "Phụ đề có thể hợp với hình của cảnh khác hơn",
    "graphic_context": "Đồ họa có thể hợp với lời thoại của cảnh khác hơn",
    "graphic_repeat": "Đồ họa gần trùng với cảnh trước",
    "direction_conflict": "Chuyển động minh họa khác hành động trong lời thoại",
    "order_uncertain": "Chưa thấy rõ hai thao tác theo thứ tự lời đọc",
    "order_reverse": "Có thể đảo thứ tự thao tác, cần xem lại",
    "similar": "Hình gần trùng với cảnh khác",
    "abrupt": "Hình thay đổi đột ngột",
    "freeze": "Hình gần như đứng yên ≥ 1 giây",
    "repeat": "Lặp tư liệu",
    "soft": "Nguồn ít chi tiết",
    "mismatch": "Hình gần với nội dung cảnh khác hơn",
    "long": "Giữ cảnh quá 6 giây",
    "brief": "Phụ đề dưới 1 giây",
    "fast": "Phụ đề trên 22 ký tự/giây",
    "overflow": "Phụ đề quá dài",
}
FIXABLE = {"abrupt", "freeze", "repeat", "soft", "similar"}


def issue(code, at, slot=None):
    return dict(code=code, at=round(at, 3), label=LABELS[code], slot=slot)


def subtitle_issues(body):
    for cue in re.split(r"\n\s*\n", body.strip()):
        _, times, *lines = cue.splitlines()
        a, b = map(timestamp, times.split(" --> "))
        if b - a < 1000:
            yield issue("brief", a / 1000)
        if len(lines) > 2 or any(len(line) > 40 for line in lines):
            yield issue("overflow", a / 1000)
        if len(" ".join(lines)) * 1000 > 22 * (b - a):
            yield issue("fast", a / 1000)


def inspect_slots(slots, deltas, fps):
    seen = set()
    for slot in slots:
        s = slot["shot"]
        key = slot["key"]
        asset = slot.get("asset") or {}
        start, end = s["start"], s["end"]
        if end - start > 6.01:
            yield issue("long", start, key)
        if name := asset.get("file"):
            if name in seen:
                yield issue("repeat", start, key)
            seen.add(name)
        if asset.get("detail", {}).get("state") == "soft":
            yield issue("soft", start, key)
        still = 0
        first = max(1, round(start * fps))
        last = min(len(deltas), round(end * fps))
        for i in range(first, last):
            still = still + 1 if deltas[i] < 0.04 else 0
            if still == fps:
                yield issue("freeze", (i - fps + 1) / fps, key)
        for event in cadence_events(deltas, fps, start, end):
            yield dict(issue(event["code"], event["at"], key), until=event["until"], events=event["events"])
        if first < last:
            peak = max(range(first, last), key=deltas.__getitem__)
            if deltas[peak] > 35:
                yield issue("abrupt", peak / fps, key)


def compare_queries(candidates, matrix):
    if len(matrix) != len(candidates) or any(len(row) != len(candidates) for row in matrix):
        raise ValueError("Invalid scores")
    if not all(math.isfinite(x) for row in matrix for x in row):
        raise ValueError("Invalid scores")
    for i, (key, at, term) in enumerate(candidates):
        best = max(range(len(matrix)), key=lambda j: matrix[j][i])
        gap = matrix[best][i] - matrix[i][i]
        if gap > 0.055 and candidates[best][2] != term:
            yield dict(issue("mismatch", at, key), alternative=candidates[best][0], margin=round(gap, 4))


def analyze(folder, board, quality, deltas, fps):
    slots = list(media_slots(board))
    findings = list(inspect_slots(slots, deltas, fps))
    cues, caption_report, flags = captions(folder, board, issue)
    findings.extend(flags)
    if quality.get("burn_captions") and cues:
        findings.extend(subtitle_issues((folder / "voice.srt").read_text("utf-8-sig")))
    metrics, extra = audit(folder, slots, issue, compare_queries, cues=cues)
    metrics["captions"] = caption_report
    findings.extend(extra)
    metrics["graphics"], graphic_flags = graphic_audit(folder, slots, issue, cues=cues)
    findings.extend(graphic_flags)
    findings.sort(key=lambda flag: flag["at"])
    report = dict(
        revision=folder.name,
        **metrics,
        motion_review=dict(
            shots=len(slots),
            frames=len(deltas),
            fps=fps,
            clusters=sum(i["code"] in {"motion_pulse", "stutter"} for i in findings),
        ),
        technical_score=quality["score"],
        issues=findings,
    )
    save(folder / "critic.json", report)
    return report


def better(old, new):
    """Accept a strict improvement without introducing new warnings elsewhere."""

    def counts(data):
        return Counter((i["slot"], i["code"]) for i in data["issues"])

    return (
        new["technical_score"] >= old["technical_score"]
        and new["semantic_check"] == old["semantic_check"]
        and new.get("caption_frames", 0) >= old.get("caption_frames", 0)
        and new.get("captions", {}).get("status") == old.get("captions", {}).get("status")
        and new.get("captions", {}).get("checked", 0) >= old.get("captions", {}).get("checked", 0)
        and new["frames_checked"] >= old["frames_checked"]
        and new.get("basis") == old.get("basis")
        and all(
            key in new.get("observations", {})
            and new["observations"][key].get("caption_frames", 0) >= obs.get("caption_frames", 0)
            and all(
                metric not in obs or new["observations"][key].get(metric, -2) >= obs[metric] - 0.035
                for metric in ("similarity", "caption_similarity")
            )
            for key, obs in old.get("observations", {}).items()
        )
        and (
            old.get("aesthetic_score") is None
            or (new.get("aesthetic_score") or 0) >= old["aesthetic_score"] - 2
        )
        and (old.get("laion") is None or new.get("laion", -100) >= old["laion"] - 0.25)
        and all(
            new.get("graphics", {}).get(metric, 0) >= old.get("graphics", {}).get(metric, 0)
            for metric in ("frames_checked", "caption_frames")
        )
        and not new.get("graphics", {}).get("failed")
        and new.get("graphics", {}).get("checked", 0) >= old.get("graphics", {}).get("checked", 0)
        and not new.get("action_check_failed")
        and old.get("action_order", {}).keys() <= new.get("action_order", {}).keys()
        and counts(new) < counts(old)
    )
