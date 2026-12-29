"""Local editorial checks. Source matching does not establish factual truth."""
import math
import re
from datetime import date
from urllib.parse import urlsplit

RATE = 165  # whitespace units per minute, approximate, before pauses
ENGLISH = set("the a an of to in for with and or that this is are it from you lets build different such as add one several how your can on by have be was will which into".split())
NUMBERS = re.compile(r"(?<!\w)\d+(?:[.,]\d+)?%?(?!\w)")
STRONG = re.compile(r"\b(?:luôn luôn|chắc chắn|bắt buộc|duy nhất|chỉ là|tất cả|đã thử nghiệm|đã kiểm thử|tốt nhất|cốt lõi|always|never|only|guaranteed)\b", re.I)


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
        shots.append(dict(scene=number, start=start + left, end=start + right,
                          visual=cues[i * len(cues) // count],
                          narration=" ".join(words[first:last])))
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
    verified = {}
    for fact in brief["facts"]:
        url, quote = fact["url"], fact["quote"]
        if len(quote.strip()) >= 20 and quote in available.get(url, ""):
            verified.setdefault(url, []).append(quote)

    def flag(code, message, scene=0):
        issues.append(dict(code=code, scene=scene, message=message))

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
        if abs(spoken - duration) > max(5, duration * .35):
            flag("pacing", f"Lời đọc khoảng {spoken}s, cảnh dự kiến {duration}s. Điều chỉnh lời hoặc thời gian demo.", index)
        if vi and foreign(text):
            flag("language", "Có đoạn có thể chưa được Việt hóa. Giữ nguyên văn nguồn ở phần trích dẫn.", index)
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
            if set(NUMBERS.findall(sentence)) - numbers:
                risks.append("số liệu chưa có trong trích dẫn")
            if STRONG.search(sentence) and not exact:
                risks.append("khẳng định mạnh cần đối chiếu")
            if risks:
                flag("claim", f"Câu {len(claims)+1}: " + ", ".join(risks), index)
            claims.append(dict(scene=index, text=sentence, urls=exact or urls,
                               status="QUOTE_MATCH" if exact else "CHECK_MEANING" if urls else "NO_SOURCE"))
        scenes.append(dict(scene=index, units=size, spoken_seconds=spoken, planned_seconds=duration,
                           visual_cues=cues, citations=urls))
        clock += duration

    # Language editions do not constitute independent publishers.
    hosts = {urlsplit(u).hostname.removeprefix("www.") for u in used}
    hosts = {"wikipedia.org" if host.endswith(".wikipedia.org") else host for host in hosts}
    if len(hosts) < 2:
        flag("diversity", "Chưa có hai tên miền được dẫn. Bổ sung nguồn độc lập khi có thể.")
    if brief["needs_verification"]:
        flag("open", f"Còn {len(brief['needs_verification'])} mục do tác giả đánh dấu cần kiểm tra.")
    if any(int(y) < year for tag in brief["tags"] for y in re.findall(r"\b20\d\d\b", tag)):
        flag("metadata", "Kiểm tra thẻ có năm cũ, giữ lại nếu phù hợp chủ đề.")
    estimate = seconds(units)
    if abs(estimate - target) > target * .2:
        flag("duration", f"Lời đọc khoảng {estimate}s so với mục tiêu {target}s. Kiểm tra phần demo và khoảng nghỉ.")
    if abs(clock - target) > max(5, target * .1):
        flag("timeline", "Tổng thời gian cảnh và mở đầu lệch mục tiêu hơn mức cho phép.")
    weights = dict(duration=15, timeline=5, pacing=10, language=15, source=15,
                   claim=10, diversity=5, open=5, visual=10, metadata=5, hook=5)
    deductions = {}
    for code, weight in weights.items():
        affected = {i["scene"] for i in issues if i["code"] == code}
        if affected:
            if code in ("pacing", "source", "claim", "visual"):
                weight = math.ceil(weight * len(affected) / len(scenes))
            deductions[code] = weight
    score = 100 - sum(deductions.values())
    quality = dict(score=score, status="NEEDS_REVIEW" if issues else "READY_FOR_REVIEW",
                   deductions=deductions, units=units, rate=RATE, spoken_seconds=estimate, planned_seconds=clock,
                   target_seconds=target, cited_hosts=len(hosts), issues=issues,
                   scenes=scenes, claims=claims)
    return quality, shots


def enrich(brief):
    quality, shots = review(brief)
    return dict(brief, quality=quality, storyboard=shots)


def timestamp(n):
    return f"{n//60:02d}:{n%60:02d}"


def markdown(brief, task, version):
    q = brief["quality"]
    lines = [f"# {brief['titles'][0]}", "", f"{task} · v{version} · {q['status']} · {q['score']}/100",
             "", f"Mục tiêu {timestamp(q['target_seconds'])} · Dựng {timestamp(q['planned_seconds'])} · "
             f"Đọc ước tính {timestamp(q['spoken_seconds'])} ({q['units']} đơn vị, {q['rate']}/phút).",
             "", "Điểm biên tập không xác nhận tính đúng sai. Thời lượng chưa đo qua TTS.",
             "", "## Cần kiểm tra"]
    if q["deductions"]:
        lines.extend(["Điểm trừ theo tiêu chí · " + " · ".join(
            f"{k} −{v}" for k, v in q["deductions"].items()), ""])
    else:
        lines.append("Chưa phát hiện lỗi bằng các quy tắc tự động. Vẫn cần đọc đối chiếu từng câu.")
    if "improvement" in brief:
        history = brief["improvement"]
        scores = " → ".join(str(score) for score in history["scores"])
        lines.extend(["", f"Điểm các bản nháp · {scores}",
                      f"Chọn vòng {history['selected_round']} (0 là bản gốc) · {history['reason']}", ""])
    for issue in q["issues"]:
        prefix = f"Cảnh {issue['scene']} — " if issue["scene"] else ""
        lines.append(f"- {prefix}{issue['message']}")
    lines.extend("- " + s for s in brief["needs_verification"])
    lines.extend(["", "## Người xem và mục tiêu", brief["audience"], "", brief["objective"],
                  "", "## Mở đầu", brief["hook"]])
    for n, scene in enumerate(brief["scenes"], 1):
        lines.extend(["", f"## Cảnh {n} · {scene['seconds']}s", scene["narration"], "",
                      "Nguồn đề xuất " + ", ".join(scene["citations"])])
    lines.extend(["", "## Kế hoạch quay dự kiến", "", "| Thời gian | Cảnh | Hình ảnh | Lời đọc |",
                  "|---|---|---|---|"])
    for shot in brief["storyboard"]:
        cells = [timestamp(shot["start"]) + "–" + timestamp(shot["end"]),
                 str(shot["scene"] or "Mở đầu"), shot["visual"], shot["narration"]]
        lines.append("| " + " | ".join(c.replace("|", r"\|").replace("\n", " ") for c in cells) + " |")
    lines.extend(["", "## Đối chiếu từng câu", "Câu diễn giải cần người đọc xác minh với nguồn."])
    for n, item in enumerate(q["claims"], 1):
        lines.append(f"{n}. Cảnh {item['scene']} · {item['status']} · {item['text']} — " + ", ".join(item["urls"]))
    lines.extend(["", "## Trích dẫn gốc"])
    for fact in brief["facts"]:
        lines.extend(["", "> " + fact["quote"], "", fact["url"]])
    lines.extend(["", "## Nguồn và thời gian truy xuất", brief["search"]])
    lines.extend(f"- {s['status']} · {s['fetched']} · {s['url']}" for s in brief["sources"])
    lines.extend(["", "## Tiêu đề", *["- " + t for t in brief["titles"]], "", "## Thumbnail",
                  brief["thumbnail"], "", "## Mô tả", brief["description"], "", ", ".join(brief["tags"]),
                  "", "## Checklist", *["- [ ] " + c for c in brief["checklist"]]])
    return "\n".join(lines) + "\n"

