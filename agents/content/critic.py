"""Local editorial checks. Source matching does not establish factual truth."""

import math
import re
from datetime import date

from agents.content.story import idea_pairs, style_checks
from services.editorial import score_issues
from services.research.evidence import (
    conflicts,
    index_sources,
    publisher,
    shared_origins,
    source_disagreements,
)

RATE = 165  # whitespace units per minute, approximate, before pauses
ENGLISH = set(
    "the a an of to in for with and or that this is are it from you lets build different such as add one several how your can on by have be was will which into".split()
)
NUMBERS = re.compile(r"(?<!\w)\d+(?:[.,]\d+)?%?(?!\w)")
STRONG = re.compile(
    r"\b(?:luôn luôn|chắc chắn|bắt buộc|duy nhất|chỉ là|tất cả|đã thử nghiệm|đã kiểm thử|tốt nhất|cốt lõi|always|never|only|guaranteed)\b",
    re.I,
)


def vietnamese(language):
    return language.strip().casefold().startswith(("vi", "tiếng việt", "tieng viet"))


def foreign(text):
    # Do not reject isolated product names or a short technical phrase.
    words = re.findall(r"[^\W\d_]+", text.casefold())
    run = common = 0
    for word in words:
        if word.isascii():
            run += 1
            common += word in ENGLISH
            if run >= 6 and common >= 2:
                return True
        else:
            run = common = 0
    return len(words) >= 10 and all(word.isascii() for word in words)


def seconds(units):
    return max(1, round(units * 60 / RATE))


def split_shots(scene, number, start):
    """Divide visual cues and narration on the planned timeline without losing words."""
    duration = scene["seconds"]
    cues = [part.strip() for part in scene["visual"].split("|") if part.strip()] or [scene["visual"]]
    words = scene["narration"].split()
    count = min(duration, 240, max(len(cues), math.ceil(duration / 15)))
    shots = []
    for i in range(count):
        left, right = i * duration // count, (i + 1) * duration // count
        first, last = i * len(words) // count, (i + 1) * len(words) // count
        shots.append(
            dict(
                scene=number,
                start=start + left,
                end=start + right,
                visual=cues[i * len(cues) // count],
                narration=" ".join(words[first:last]),
            )
        )
    return shots, len(set(cues))


def review(brief, year=None):
    year = year or date.today().year
    issues, shots, scenes, claims = [], [], [], []
    target = brief["target_minutes"] * 60
    vi = vietnamese(brief["language"])
    hook = brief["hook"]
    units = len(hook.split())
    clock = seconds(units)
    shots.append(dict(scene=0, start=0, end=clock, visual=brief["thumbnail"], narration=hook))
    available = {s["url"]: s["excerpt"] for s in brief["sources"] if s["status"] == "OK"}
    evidence_index, assessments = index_sources(available)
    verified = {}
    references = {}
    for number, fact in enumerate(brief["facts"], 1):
        url, quote = fact["url"], fact["quote"]
        if len(quote.strip()) >= 20 and quote in available.get(url, ""):
            verified.setdefault(url, []).append(quote)
            references.setdefault((url, quote), number)

    def flag(code, message, scene=0):
        issues.append(dict(code=code, scene=scene, message=message))

    disagreements = source_disagreements(evidence_index)
    if disagreements:
        flag("open", "Có dấu hiệu mâu thuẫn giữa các đoạn nguồn. Kiểm tra phạm vi, thời điểm và đơn vị.")
    if clock > 10:
        flag("hook", "Mở đầu có thể dài hơn 10 giây.")
    if vi and foreign(hook):
        flag("language", "Kiểm tra ngôn ngữ phần mở đầu.")
    used = set()
    for index, scene in enumerate(brief["scenes"], 1):
        text, duration = scene["narration"], scene["seconds"]
        size = len(text.split())
        units += size
        spoken = seconds(size)
        if abs(spoken - duration) > max(5, duration * 0.35):
            flag(
                "pacing",
                f"Lời đọc khoảng {spoken}s, cảnh dự kiến {duration}s. Điều chỉnh lời hoặc thời gian demo.",
                index,
            )
        if vi and foreign(text):
            flag(
                "language", "Có đoạn có thể chưa được Việt hóa. Giữ nguyên văn nguồn ở phần trích dẫn.", index
            )
        parts, cues = split_shots(scene, index, clock)
        shots.extend(parts)
        if cues < math.ceil(duration / 20):
            flag("visual", "Thiếu chỉ dẫn hình ảnh riêng cho từng đoạn quay.", index)
        urls = list(dict.fromkeys(u for u in scene["citations"] if u in verified))
        used.update(urls)
        if not urls or len(urls) != len(set(scene["citations"])):
            flag("source", "Thiếu trích dẫn đã đối chiếu cho cảnh này.", index)
        quotes = [q for u in urls for q in verified[u]]
        numbers = set(NUMBERS.findall(" ".join(quotes)))
        for sentence in re.split(r"(?<=[.!?])\s+|\n+", text):
            sentence = sentence.strip()
            if not sentence:
                continue
            exact = [u for u in urls if any(sentence in q for q in verified[u])]
            risks = []
            differing = conflicts(sentence, evidence_index)
            if differing:
                reasons = sorted({reason for values in differing.values() for reason in values})
                risks.append("có thể mâu thuẫn về " + ", ".join(reasons) + " · " + " · ".join(differing))
            if set(NUMBERS.findall(sentence)) - numbers:
                risks.append("số liệu chưa có trong trích dẫn")
            if STRONG.search(sentence) and not exact:
                risks.append("khẳng định mạnh cần đối chiếu")
            if risks:
                flag("claim", f"Câu {len(claims) + 1}: " + ", ".join(risks), index)
            claims.append(
                dict(
                    scene=index,
                    text=sentence,
                    urls=exact or urls,
                    conflicts=differing,
                    risks=risks,
                    quote_ids=[
                        number
                        for (url, quote), number in references.items()
                        if url in exact and sentence in quote
                    ],
                    status="POSSIBLE_CONFLICT"
                    if differing
                    else "QUOTE_MATCH"
                    if exact
                    else "CHECK_MEANING"
                    if urls
                    else "NO_SOURCE",
                )
            )
        scenes.append(
            dict(
                scene=index,
                units=size,
                spoken_seconds=spoken,
                planned_seconds=duration,
                visual_cues=cues,
                citations=urls,
            )
        )
        clock += duration

    # Language editions do not constitute independent publishers.
    for number, message in style_checks(brief["scenes"]):
        flag("style", message, number)
    hosts = {publisher(u) for u in used}
    # Shared metadata is advisory. A common quotation alone cannot establish ownership.
    shared_origins(brief["sources"], used, assessments)
    if len(hosts) < 2:
        flag("diversity", "Chưa có hai tên miền được dẫn. Bổ sung nguồn độc lập khi có thể.")
    if brief["needs_verification"]:
        flag("open", f"Còn {len(brief['needs_verification'])} mục do tác giả đánh dấu cần kiểm tra.")
    if any(int(y) < year for tag in brief["tags"] for y in re.findall(r"\b20\d\d\b", tag)):
        flag("metadata", "Kiểm tra thẻ có năm cũ, giữ lại nếu phù hợp chủ đề.")
    estimate = seconds(units)
    if abs(estimate - target) > target * 0.2:
        flag(
            "duration",
            f"Lời đọc khoảng {estimate}s so với mục tiêu {target}s. Kiểm tra phần demo và khoảng nghỉ.",
        )
    if abs(clock - target) > max(5, target * 0.1):
        flag("timeline", "Tổng thời gian cảnh và mở đầu lệch mục tiêu hơn mức cho phép.")
    weights = dict(
        duration=15,
        timeline=5,
        pacing=10,
        language=15,
        source=15,
        claim=10,
        diversity=5,
        open=5,
        visual=10,
        style=5,
        metadata=5,
        hook=5,
    )
    score, deductions = score_issues(
        issues,
        weights,
        proportional=("pacing", "source", "claim", "visual"),
        unit_key="scene",
        unit_count=len(scenes),
    )
    quality = dict(
        score=score,
        status="NEEDS_REVIEW" if issues else "READY_FOR_REVIEW",
        deductions=deductions,
        units=units,
        rate=RATE,
        spoken_seconds=estimate,
        planned_seconds=clock,
        target_seconds=target,
        cited_hosts=len(hosts),
        source_assessments=assessments,
        source_disagreements=disagreements,
        issues=issues,
        scenes=scenes,
        claims=claims,
        idea_pairs=list(idea_pairs(claims)),
    )
    return quality, shots


def enrich(brief):
    quality, shots = review(brief)
    return dict(brief, quality=quality, storyboard=shots)
