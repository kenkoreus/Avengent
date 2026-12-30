"""Procedural, text-free illustrations. Coordinates refer to the 1080p camera plane."""

import re
from functools import lru_cache
from math import cos, exp, pi, sin, tau

from PIL import Image, ImageDraw, ImageOps

from agents.production import diagrams
from agents.production.motion import smooth

SIZE = (1920, 1080)
# Only recognise visual subjects, never turn a narration fragment into a search query.
CUES = {
    "flow": r"luồng khí|dòng khí|dòng chảy|airflow|streamlines|fluid flow",
    "rail": r"đường sắt|tàu hỏa|đi tàu|railway|train station",
    "route": r"hành trình|tuyến đường|đổi chuyến|bản đồ|lộ trình|route map|itinerary",
    "network": r"mạng máy tính|kết nối|liên kết|mạng lưới|internet|network|servers?|web|arpanet",
    "sound": r"âm thanh|nhịp điệu|sóng âm|dao động|tần số|waveform|sound wave|frequency|rhythm",
    "leaf": r"gân lá|chiếc lá|phiến lá|gân chính|mép lá|leaf|leaves|foliage",
    "branch": r"phân nhánh|phân cấp|cây quyết định|branching|hierarchy|decision tree",
    "mix": r"trộn bột|nhồi bột|bột khô|khuấy|mixing flour|kneading|stirring|dough",
    "sky": r"bầu trời|chân trời|bình minh|hoàng hôn|khí quyển|horizon|clouds?|sky|sunset|sunrise",
    "drive": r"bánh răng|truyền động|cơ cấu quay|gears?|gearbox",
}


def motif(shot):
    chosen = shot.get("motif")
    if diagrams.valid(chosen):
        return chosen
    if chosen in CUES:
        return chosen
    if (shot.get("asset") or {}).get("strategy") == "graphic":
        plan = diagrams.infer(shot.get("visual") or "")
        if plan:
            return plan
    for value in ((shot.get("asset") or {}).get("query"), shot.get("visual"), shot.get("excerpt")):
        if not value:
            continue
        for name, pattern in CUES.items():
            if re.search(r"\b(?:" + pattern + r")\b", value, re.I):
                return name
    return None


def review_graphic(shot, proposed, previous):
    """Check action cues before rasterization. Never substitute an unrelated illustration."""
    if (shot.get("asset") or {}).get("strategy") != "graphic" or shot.get("motif"):
        return proposed
    description = shot.get("visual") or ""
    narration = shot.get("excerpt") or ""
    explicit = diagrams.infer(description)
    action = diagrams.infer(narration)
    chosen = proposed
    reason = "matched" if proposed else "review_missing"
    if explicit and action and explicit.split(":")[1] != action.split(":")[1]:
        reason = "review_conflict"
    elif action and not explicit:
        chosen, reason = action, "narrated_action"
    if previous and chosen == previous and not explicit and not action:
        for name, pattern in CUES.items():
            if name != previous and re.search(r"\b(?:" + pattern + r")\b", narration, re.I):
                chosen, reason = name, "alternate_subject"
                break
    if previous and chosen == previous and reason != "review_conflict":
        reason = "review_repeat"
    shot["graphic_review"] = dict(initial=proposed, selected=chosen, reason=reason)
    return chosen


def stage_shots(shots, previous=None):
    """Track continuous illustrations within one narrated scene, never across scenes."""
    last = None
    for shot in shots:
        name = review_graphic(shot, motif(shot), previous if shot is shots[0] else None)
        if name is None and shot.get("layout") == "focus" and not shot.get("asset", {}).get("query"):
            name = last
        if name:
            shot["motif"] = name
        last = name
    i = 0
    while i < len(shots):
        j = i + 1
        name = shots[i].get("motif")
        while name and j < len(shots) and shots[j].get("motif") == name:
            j += 1
        if j > i + 1:
            for item in shots[i:j]:
                item["motion_span"] = [shots[i]["start"], shots[j - 1]["end"]]
        i = j


def ease(p):
    p = min(1, max(0, p))
    return p * p * p * (10 + p * (-15 + 6 * p))


def camera(p, depth=1):
    return (ease(p) - 0.5) * 160 * depth


@lru_cache(maxsize=6)
def backdrop(top, bottom):
    return ImageOps.colorize(Image.linear_gradient("L").resize(SIZE), top, bottom)


def dot(d, x, y, r, color):
    d.ellipse((x - r, y - r, x + r, y + r), fill=color)


def line(d, points, color, w):
    d.line(points, fill=color, width=w, joint="curve")


def mix(a, b, t):
    return tuple(x + (y - x) * t for x, y in zip(a, b, strict=True))


def landscape(d, p, t, train):
    x = 1360 - camera(p, 0.09)
    y = 314 - 42 * ease(p)
    for r, alpha in [(261, 14), (196, 30), (145, 60), (114, 255)]:
        dot(d, x, y, r, (255, 243, 187, alpha))
    for j in range(8):
        x = (j * 431 + t * (5 + j) + camera(p, 0.35)) % 2460 - 270
        y = 165 + (j * 89) % 370
        d.rounded_rectangle((x, y, x + 183 + j * 14, y + 8), 4, fill=(255, 255, 255, 90))
        d.rounded_rectangle((x + 36, y - 15, x + 147, y - 10), 3, fill=(255, 255, 255, 55))
    for i, c in enumerate(["#8aadc1", "#547e9e", "#2f5479", "#152f4d"]):
        shift = camera(p, [0.18, 0.42, 0.86, 1.6][i])
        points = []
        for k in range(-12, 64):
            x = k * 40
            y = (
                560
                + 114 * i
                + 80 * sin(x * 0.004 + i * 4.3)
                + 42 * sin(x * 0.011 + i)
                + 17 * cos(x * 0.021 + i * 2)
            )
            points.append((x - shift, y))
        d.polygon(points + [(2500, 1080), (-400, 1080)], fill=c)
        line(d, points, (255, 230, 170, 96), 3)
    if train:
        for j in range(-2, 11):
            x = j * 240 - camera(p, 1.85)
            d.rectangle((x, 680, x + 32, 1080), fill="#14253c")
            d.polygon([(x - 80, 690), (x + 112, 690), (x + 16, 788)], fill="#14253c")
        d.rectangle((0, 667, 1920, 697), fill="#192d40")
        x = 720 + 900 * ease(p)
        for j in range(7):
            a = x - 302 * j
            d.rounded_rectangle((a - 298, 571, a, 659), 14, fill="#fff0cc")
            if j == 0:
                d.polygon([(a - 42, 571), (a + 88, 633), (a + 88, 655), (a - 50, 655)], fill="#fff0cc")
                d.polygon([(a - 19, 580), (a + 48, 612), (a - 19, 612)], fill="#153953")
            d.rectangle((a - 298, 628, a, 642), fill="#e85939")
            for k in range(6):
                q = a - 282 + 44 * k
                d.rounded_rectangle((q, 586, q + 34, 615), 6, fill="#14374a")
            for k in (36, 260):
                dot(d, a - k, 658, 10, "#14243a")
    else:
        for i in range(5):
            x = 430 + 70 * i + 105 * t
            y = 313 + 45 * cos(i * 2) + 30 * sin(t + i)
            span = 14 + 8 * i
            flap = 11 + 10 * sin(4 * t + i)
            line(d, [(x - span, y - flap), (x, y), (x + span, y - flap)], "#193759", 4)
    for k in range(-6, 36):
        x = k * 73 - camera(p, 2.7)
        h = 100 + 135 * (1 + cos(3 * k)) * 0.5
        d.polygon([(x - 63, 1080), (x, 1080 - h), (x + 63, 1080)], fill="#0a2133")


def links(d, p, t, route, variant):
    gold = "#ffbf72"
    cyan = "#66f5d4"
    for j in range(-3, 14):
        y = 85 * j
        x = camera(p, 0.24)
        line(d, [(0, y), (1920, y)], (111, 209, 224, 24), 2)
        line(d, [(j * 185 - x, 0), (j * 185 - 260 - x, 1080)], (111, 209, 224, 24), 2)
    if route:
        nodes = [(300, 665), (594, 665), (865, 394), (1190, 394), (1400, 604), (1630, 604)]
        edges = [(i, i + 1) for i in range(5)]
        for delta in (-150, 170):
            line(d, [(x, y + delta) for x, y in nodes], (109, 189, 191, 65), 10)
    else:
        nodes = [(350, 535), (690, 288), (1030, 514), (1320, 212), (1580, 530), (1260, 771), (661, 743)]
        edges = [(0, 1), (1, 2), (2, 3), (3, 4), (4, 5), (5, 2), (2, 6), (6, 0), (1, 6)]
    nodes = [
        ((1920 - x if variant and not route else x) - camera(p, 0.68), y + (0 if route else 17 * sin(t + i)))
        for i, (x, y) in enumerate(nodes)
    ]
    for i, (a, b) in enumerate(edges):
        x, y = nodes[a], nodes[b]
        progress = (
            min(1, max(0, (0.08 + 0.98 * ease(p)) * len(edges) - i))
            if route
            else smooth((p - 0.04 * i) / 0.26)
        )
        line(d, [x, y], "#365c70", 14 if route else 5)
        line(d, [x, mix(x, y, progress)], cyan, 11 if route else 4)
        if route and 0 < progress < 1:
            for r in (40, 23, 12):
                dot(d, *mix(x, y, progress), r, (255, 203, 112, 80 if r > 12 else 255))
        elif not route and progress == 1:
            dot(d, *mix(x, y, (0.57 * t + i * 0.19) % 1), 8, gold)
    for i, (x, y) in enumerate(nodes):
        r = 17 if route else 33 if i != 2 else 51
        dot(d, x, y, r + 13 + 7 * sin(t * 3 + i), (68, 247, 220, 32))
        dot(d, x, y, r, cyan if i % 3 else gold)
        dot(d, x, y, r - 6, "#09293d")
        dot(d, x, y, r * 0.38, "#ffefcf")


def botanical(d, p, t, leaf):
    for j in range(26):
        x = (j * 277 - camera(p, 0.25)) % 2140 - 110
        y = (j * 367 + 24 * sin(t + j)) % 1120
        dot(d, x, y, 18 + 31 * (1 + cos(j)), (114, 217, 153, 13))

    def point(u, v):
        z = 0.96 + 0.09 * ease(p)
        return (
            960 + z * ((u - 0.5) * 1180 + v * 120) - camera(p, 0.44),
            484 + z * ((0.5 - u) * 490 + v * 346) + 12 * sin(t + u),
        )

    def width(u):
        return max(0, sin(pi * u)) ** 0.83

    if leaf:
        spine = [point(j / 100, 0) for j in range(101)]
        for side, color in [(-1, "#29aa79"), (1, "#188367")]:
            border = [point(j / 100, side * width(j / 100)) for j in range(101)]
            d.polygon(spine + border[::-1], fill=color)
            line(d, border, "#90d68a", 4)
    for i in range(1, 11):
        u = i / 13
        for side in [-1, 1]:

            def branch(v):
                a = u + 0.17 * v
                return point(a, side * width(a) * v * 0.96)

            f = 0.12 + 0.88 * ease((p - 0.043 * i) / 0.33)
            line(d, [branch(f * j / 20) for j in range(21)], "#a0dd8b", 5)
            for j in (2, 4, 6, 8):
                v = j / 10
                if v >= f:
                    continue
                a = u + 0.17 * v
                b = a + 0.08 * min(1, (f - v) * 6)
                line(d, [branch(v), point(b, side * width(b) * (v + 0.06))], "#80c987", 3)
            if not leaf:
                dot(d, *branch(f), 9, "#fce69d")
    line(d, [point(-0.14 + i * 0.0114, 0) for i in range(101)], "#dbeca5", 10)
    for j in range(3):
        dot(d, *point((p * 1.3 + j * 0.34) % 1, 0), 8, "#fff7bc")
    if leaf:
        for u, v, r in [(0.33, 0.42, 29), (0.39, 0.47, 12), (0.67, -0.45, 18)]:
            x, y = point(u, v)
            dot(d, x + 4, y + 8, r, (0, 40, 46, 85))
            dot(d, x, y, r, (199, 255, 247, 128))
            dot(d, x - r * 0.31, y - r * 0.42, r * 0.28, "#f7fffa")


def mechanism(d, p, t, mixing):
    if mixing:
        x = 960 - camera(p, 0.56)
        y = 500
        for r, c in [
            (415, "#271f30"),
            (395, "#76bdbd"),
            (372, "#e5f5db"),
            (348, "#256063"),
            (326, "#e3a86a"),
        ]:
            dot(d, x, y, r, c)
        for j in range(9):
            phase = j * tau / 9 + t * 1.5
            line(
                d,
                [
                    (x + (305 - 2 * i) * cos(phase - i * 0.051), y + (305 - 2 * i) * sin(phase - i * 0.051))
                    for i in range(120)
                ],
                "#ffda95",
                14,
            )
        for j in range(52):
            a = j * 2.4 + t * 1.5
            r = 45 + 5 * (j % 51)
            dot(d, x + r * cos(a), y + r * sin(a), max(1, (1 - p) * 12), "#fff0c9")
        a = 2.8 * t
        x += 157 * cos(a)
        y += 157 * sin(a)
        end = (x + 410, y - 310)
        for color, w in [("#753c2c", 62), ("#dc8c54", 48), ("#ffc87b", 18)]:
            line(d, [(x, y), end], color, w)
        dot(d, x, y, 78, "#b15e36")
        dot(d, x - 7, y - 5, 65, "#e99a5a")
        dot(d, *end, 24, "#e99a5a")
        return
    for x, sign, color in [(720, 1, "#70e4e0"), (1200, -1, "#ffbd66")]:
        x -= camera(p, 0.64)
        a = sign * t * 0.6 + (pi / 16 if sign < 0 else 0)
        for k in range(16):
            b = a + k * tau / 16
            d.polygon(
                [
                    (x + r * cos(b + v), 490 + r * sin(b + v))
                    for r, v in [(210, -0.11), (264, -0.07), (264, 0.07), (210, 0.11)]
                ],
                fill=color,
            )
        for r, c in [(219, color), (169, "#162738"), (78, color), (35, "#162738")]:
            dot(d, x, 490, r, c)
        for j in range(6):
            b = a + j * tau / 6
            line(d, [(x + 65 * cos(b), 490 + 65 * sin(b)), (x + 177 * cos(b), 490 + 177 * sin(b))], color, 31)


def flow(d, p, t):
    # Qualitative streamlines. No simulated measurements.
    def trace(x, lane):
        a = (x - 940) / 460
        arch = exp(-a * a)
        return (x, 475 + lane * 58 + arch * (-88 + (74 if lane > 0 else -76) * exp(-abs(lane) * 0.17)))

    for lane in range(-7, 8):
        if not lane:
            continue
        color = "#92e7ff" if lane < 0 else "#70f5cb"
        line(d, [trace(x, lane) for x in range(0, 1930, 10)], (104, 206, 218, 64), 3)
        for j in range(5):
            x = (j * 440 + lane * 137 + t * 375) % 2200 - 100
            line(d, [trace(x - i, lane) for i in range(0, 74, 4)], color, 5)
            dot(d, *trace(x, lane), 5, "#efffff")
    upper = []
    lower = []
    for i in range(201):
        u = i / 200
        x = 490 + 940 * u
        y = 443 - 57 * sin(pi * u) + 63 * u
        thickness = 153 * u**0.5 * (1 - u)
        upper.append((x, y - thickness))
        lower.append((x, y + thickness))
    d.polygon(upper + lower[::-1], fill="#8db6ce")
    line(d, upper, "#e0fafc", 6)
    line(d, lower, "#5088a9", 4)


def render(name, p, t, variant):
    if diagrams.valid(name):
        return diagrams.render(name, p, t)
    colors = {
        "sky": ("#104583", "#ffe5b7"),
        "rail": ("#416098", "#ffd095"),
        "leaf": ("#092f33", "#135643"),
        "branch": ("#13283c", "#103d3f"),
        "mix": ("#8e5341", "#402633"),
        "sound": ("#151938", "#321d44"),
    }
    image = backdrop(*colors.get(name, ("#07182a", "#133853"))).copy()
    d = ImageDraw.Draw(image, "RGBA")
    if name == "flow":
        flow(d, p, t)
    elif name in ("sky", "rail"):
        landscape(d, p, t, name == "rail")
    elif name in ("route", "network"):
        links(d, p, t, name == "route", variant)
    elif name in ("leaf", "branch"):
        botanical(d, p, t, name == "leaf")
    elif name in ("mix", "drive"):
        mechanism(d, p, t, name == "mix")
    else:
        for j in range(18):
            points = []
            for i in range(181):
                u = i / 180
                x = 115 + 1690 * u
                envelope = sin(pi * u) ** 2 * (0.35 + 0.65 * exp(-(((u - 0.25 - 0.5 * ease(p)) / 0.24) ** 2)))
                y = 505 + (j - 9) * 6 + 270 * envelope * sin(u * 14 - 3 * t + 0.12 * j)
                points.append((x, y))
            line(d, points, (90 + 9 * j, 224 - 5 * j, 230, 184), 4)
    return image
