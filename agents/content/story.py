"""Local editorial choices and advisory timing checks."""

import json
import re

from services.research.evidence import signals

FORMATS = {
    "guide": (
        "Hướng dẫn",
        "Show the obstacle",
        "Walk one example through each step",
        "Give a check for success",
    ),
    "compare": (
        "So sánh",
        "Pose a choice",
        "Apply the same scenario and criteria to both options",
        "Say when each fits",
    ),
    "story": (
        "Kể chuyện",
        "Open at a turning point",
        "Trace one documented case through cause and consequence",
        "Return to the opening with the consequence",
    ),
    "explain": (
        "Giải thích",
        "Ask a concrete question",
        "Develop one illustrative example from simple to complex",
        "Answer the opening in practical terms",
    ),
}


def outline(job):
    override = re.search(r"\[story:(guide|compare|story|explain)\]", job.get("instructions") or "", re.I)
    topic = job["topic"].casefold()
    if override:
        key = override[1].lower()
    elif re.search(r"\b(so sánh|vs|versus|compare|nên chọn)\b", topic):
        key = "compare"
    elif re.search(r"\b(hướng dẫn|cách làm|how to|tutorial)\b", topic):
        key = "guide"
    elif re.search(r"\b(lịch sử|câu chuyện|history of)\b", topic):
        key = "story"
    else:
        key = "explain"
    label, opening, example, ending = FORMATS[key]
    return dict(format=label, opening=opening, example=example, ending=ending)


def style_checks(scenes):
    previous = {}
    for number, scene in enumerate(scenes, 1):
        text = scene["narration"].casefold()
        if re.search(
            r"\b(trong thời đại ngày nay|như chúng ta đều biết|in today's fast-paced world|as we all know)\b",
            text,
        ):
            yield number, "Lời dẫn rập khuôn. Thử mở bằng một hành động cụ thể."
        for sentence in re.split(r"(?<=[.!?])\s+|\n+", text):
            words = re.findall(r"\w+", sentence)
            if len(words) < 10:
                continue
            first = previous.setdefault(tuple(words), number)
            if first != number:
                yield number, f"Lặp câu ở cảnh {first}. Kiểm tra xem có cần nhắc lại."
                break


def timing_notes(script, timeline):
    """Read measured boundaries only. Never edit approved scripts or rendered files."""
    try:
        scenes = json.loads(script)["scenes"]
        clips = timeline["scenes"]
        if len(clips) != len(scenes) + 1:
            return []
        notes = []
        for i, clip in enumerate(clips):
            if clip["index"] != i:
                return []
            actual = clip["end"] - clip["start"]
            planned = scenes[i - 1]["seconds"] if i else 10
            if planned <= 0 or actual <= 0:
                return []
            delta = actual - planned
            if (i and abs(delta) > max(2, planned * 0.15)) or (not i and delta > 0):
                label = f"Cảnh {i}" if i else "Mở đầu"
                action = "rút gọn lời" if delta > 0 else "thêm ví dụ hoặc rút ngắn cảnh"
                notes.append((abs(delta), f"{label} đọc {actual:.1f}s / {planned}s · {action}"))
        return [line for _, line in sorted(notes, reverse=True)]
    except (ValueError, KeyError, TypeError, IndexError):
        return []


# Only flag closely overlapping passages. New numbers, polarity or a recap
# can change the purpose of a similar sentence.
RECAP = re.compile(r"^(?:tóm lại|nhắc lại|quay lại|nhìn lại|để tổng kết|in summary|to recap|returning to)\b")
FUNCTION_WORDS = set(
    "là mà thì và các những này đó đã sẽ được một có thể giúp cho để với khi bạn chúng ta the a an is are of to and can be".split()
)
ALIASES = {
    "sử dụng": "dùng",
    "ứng dụng": "ứng_dụng",
    "tự động hóa": "tự_động_hóa",
    "tiết kiệm": "tiết_kiệm",
    "thời gian": "thời_gian",
    "người dùng": "người_dùng",
    "bằng cách": "khi",
    "thực hiện": "làm",
    "cải thiện": "nâng cao",
    "bắt đầu": "khởi đầu",
    "đầu tiên": "trước tiên",
    "utilize": "use",
}
PHRASE = re.compile(r"\b(?:" + "|".join(ALIASES) + r")\b")


def idea_pairs(claims):
    prior = []
    reported = set()
    for number, item in enumerate(claims[:160], 1):
        text = item["text"].strip().casefold()
        if text.endswith("?") or RECAP.match(text) or len(text) > 600:
            continue
        raw = tuple(re.findall(r"\w+", text))
        if len(raw) < 10:
            continue
        words = re.findall(r"\w+", PHRASE.sub(lambda m: ALIASES[m.group()], text))
        content = [w for w in words if w not in FUNCTION_WORDS]
        terms = set(content)
        if len(terms) < 6:
            continue
        pairs = set(zip(content, content[1:]))
        scene = item["scene"]
        polarity = signals(text)
        for prev, idx, original, other, links, markers in prior:
            if prev == scene or original == raw or polarity != markers or (prev, scene) in reported:
                continue
            if len(other & terms) >= 0.8 * max(len(other), len(terms)) and len(links & pairs) >= 0.5 * max(
                len(links), len(pairs)
            ):
                reported.add((prev, scene))
                yield dict(first=idx, second=number, scenes=[prev, scene])
                if len(reported) >= 8:
                    return
                break
        prior.append((scene, number, raw, terms, pairs, polarity))


def draft_summary(brief, number, score):
    q = brief["quality"]
    issues = q.get("issues", [])
    return dict(
        round=number,
        score=score,
        hook_words=len(brief.get("hook", "").split()),
        style=sum(i["code"] == "style" for i in issues),
        repeats=len(q.get("idea_pairs", [])) if "idea_pairs" in q else None,
        pacing=sum(i["code"] == "pacing" for i in issues),
        risks=sum(i["code"] in ("source", "claim", "open") for i in issues),
        deviation=q["spoken_seconds"] - q["target_seconds"]
        if "spoken_seconds" in q and "target_seconds" in q
        else None,
    )
