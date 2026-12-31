"""Conservative local warnings. A match is never proof of truth."""

import re
from collections import defaultdict
from datetime import date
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


# Limited bilingual matches are review hints only. Preserve token order and numbers.
TERMS = {
    "doanh thu": "revenue",
    "lợi nhuận": "profit",
    "chi phí": "cost",
    "sản lượng": "output",
    "người dùng": "users",
    "nhiệt độ": "temperature",
    "dân số": "population",
    "trung bình": "average",
    "toàn cầu": "global",
    "năm": "in",
    "đã tăng": "increased",
    "đã giảm": "decreased",
    "rose": "increased",
    "fell": "decreased",
}
PHRASES = re.compile(r"\b(?:" + "|".join(TERMS) + r")\b")


def shared_origins(rows, used, assessments):
    seen = {}
    passages = {}
    for row in rows:
        url = row["url"]
        if url not in used:
            continue
        notes = assessments[url]
        missing = [
            label
            for field, label in (
                ("author", "tác giả"),
                ("publisher_name", "nhà xuất bản"),
                ("published", "ngày đăng"),
            )
            if not row.get(field)
        ]
        if missing:
            notes.append("thiếu metadata về " + ", ".join(missing))
        if row.get("published"):
            try:
                if date.fromisoformat(row["published"]) > date.fromisoformat(row["fetched"][:10]):
                    notes.append("ngày đăng sau ngày truy xuất")
            except (ValueError, TypeError):
                notes.append("chưa đối chiếu được ngày đăng")
        words = re.findall(r"\w+", row["excerpt"].casefold())
        chunks = set(zip(words, words[1:], words[2:], words[3:], words[4:]))
        for other, prior in passages.items():
            if len(chunks & prior) >= 12 and len(chunks & prior) >= 0.8 * min(len(chunks), len(prior)):
                for current, peer in ((url, other), (other, url)):
                    assessments[current].append("nội dung gần trùng với " + peer + ", kiểm tra nguồn gốc")
        passages[url] = chunks
        for field, label in (
            ("author", "tác giả"),
            ("publisher_name", "nhà xuất bản"),
            ("excerpt", "đoạn trích"),
        ):
            value = " ".join((row.get(field) or "").casefold().split())
            if value:
                other = seen.setdefault((field, value), url)
                if other != url:
                    assessments[url].append(f"trùng {label} với {other}, cần kiểm tra tính độc lập")


def normalize_percent(sentence):
    return re.sub(r"(?<=\d)\s*(?:percent\b|phần trăm\b|%)", "%", sentence, flags=re.I)


def tokens(sentence):
    sentence = normalize_percent(sentence)
    sentence = PHRASES.sub(lambda m: TERMS[m.group()], sentence.casefold())
    words = re.findall(r"\d+(?:[.,]\d+)?%?|[^\W\d_]+", sentence.casefold())
    return words


def signals(sentence):
    words = tokens(sentence)
    return (
        any(w in NEGATIVE for w in words),
        tuple(DIRECTION[w] for w in words if w in DIRECTION),
        tuple(w.replace(",", ".") for w in words if w[0].isdigit()),
    )


def signature(sentence):
    words = tokens(sentence)
    context = tuple(w for w in words if not w[0].isdigit() and w not in NEGATIVE and w not in DIRECTION)
    if len(context) < 3:
        return None
    return context, signals(sentence)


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
