"""Conservative local warnings. A match is never proof of truth."""

import re
from collections import defaultdict
from itertools import combinations
from urllib.parse import urlsplit

NEGATIVE = {"không", "chưa", "chẳng", "never", "not", "cannot", "no"}
DIRECTION = {
    "tăng": 1,
    "giảm": -1,
    "increases": 1,
    "decreases": -1,
    "increase": 1,
    "decrease": -1,
    "increased": 1,
    "decreased": -1,
}


def publisher(url):
    host = (urlsplit(url).hostname or "").rstrip(".").removeprefix("www.")
    if host.endswith(".wikipedia.org"):
        return "wikipedia.org"
    return host


def signature(sentence):
    words = re.findall(r"\d+(?:[.,]\d+)?%?|[^\W\d_]+", sentence.casefold())
    context = tuple(w for w in words if not w[0].isdigit() and w not in NEGATIVE and w not in DIRECTION)
    if len(context) < 3:
        return None
    return context, (
        any(w in NEGATIVE for w in words),
        tuple(DIRECTION[w] for w in words if w in DIRECTION),
        tuple(w for w in words if w[0].isdigit()),
    )


def index_sources(available):
    index = defaultdict(list)
    assessments = {}
    seen = {}
    for url, text in available.items():
        signals = []
        if not url.startswith("https://"):
            signals.append("HTTP không mã hóa")
        if publisher(url) == "wikipedia.org":
            signals.append("nguồn tổng hợp, cần kiểm tra tài liệu gốc")
        normalized = " ".join(text.casefold().split())
        if normalized in seen:
            signals.append("trùng đoạn trích với " + seen[normalized])
        seen[normalized] = url
        assessments[url] = signals or ["chưa xác minh tác giả, ngày xuất bản và phương pháp"]
        for part in re.split(r"(?<=[.!?])\s+|\n+", text):
            parsed = signature(part)
            if parsed:
                key, values = parsed
                index[key].append((url, values))
    return index, assessments


def differences(values, other):
    reasons = []
    if values[0] != other[0]:
        reasons.append("phủ định")
    if values[1] and other[1] and values[1] != other[1]:
        reasons.append("chiều thay đổi")
    if values[2] and other[2] and values[2] != other[2]:
        reasons.append("số liệu")
    return reasons


def source_disagreements(index):
    """Flag pairs independently of the script language and choice of citations."""
    warnings = []
    for context, entries in index.items():
        for (left, a), (right, b) in combinations(entries, 2):
            if left == right:
                continue
            reasons = differences(a, b)
            if reasons:
                warnings.append(dict(urls=[left, right], context=" ".join(context)[:120], reasons=reasons))
                if len(warnings) == 8:
                    return warnings
    return warnings


def conflicts(sentence, index):
    parsed = signature(sentence)
    if not parsed:
        return {}
    key, values = parsed
    result = {}
    for url, other in index.get(key, ()):
        reasons = differences(values, other)
        if reasons:
            result[url] = reasons
    return result
