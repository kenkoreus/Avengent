"""Bounded, deterministic visual grammar for qualitative process diagrams."""

import re
from functools import lru_cache
from math import cos, exp, sin

from PIL import Image, ImageDraw, ImageFilter, ImageOps

RULES = {
    "cluster": r"ngưng tụ|kết tụ|tụ lại|kết thành cụm|coalesce|condens(?:e|es|ation)|clump together",
    "fall": r"rơi xuống|lắng xuống|falling (?:drops|particles|grains)|settle down",
    "rise": r"bay lên|nổi lên|bốc hơi|rising (?:bubbles|particles)|evaporat(?:e|es|ion)",
    "orbit": r"quỹ đạo|quay quanh|orbit(?:s|ing)?",
    "sieve": r"màng lọc|qua rây|sàng lọc hạt|sieve|filter membrane",
    "diffuse": r"khuếch tán|phân tán đều|diffus(?:e|es|ion|ing)",
    "converge": r"hội tụ|gom về một điểm|converg(?:e|es|ing|ence)",
    "diverge": r"phân kỳ|tỏa ra từ một điểm|diverg(?:e|es|ing|ence)",
    "ripple": r"gợn sóng|sóng lan|sóng đồng tâm|ripples?|concentric waves",
}


def infer(description):
    text = " ".join(description.lower().split())[:500]
    matches = []
    for name, pattern in RULES.items():
        match = re.search(r"\b(?:" + pattern + r")\b", text)
        if match and not re.search(r"\b(?:không|not|without|no)\s*$", text[: match.start()]):
            matches.append(name)
    if len(matches) != 1:
        return None
    mode = matches[0]
    axis = "down" if re.search(r"\b(từ trên|hướng xuống|downward|vertical)\b", text) else "right"
    if re.search(r"\b(từ phải|sang trái|leftward|right to left)\b", text):
        axis = "left"
    palette = "amber" if re.search(r"\b(cam|đỏ|vàng|ấm|amber|gold|warm|orange)\b", text) else "sea"
    return f"diagram:{mode}:{axis}:{palette}"


def valid(name):
    return isinstance(name, str) and bool(
        re.fullmatch(r"diagram:(" + "|".join(RULES) + r"):(right|left|down):(amber|sea)", name)
    )


@lru_cache(maxsize=2)
def field(warm):
    bg = ImageOps.colorize(
        Image.radial_gradient("L").resize((1920, 1080)), "#492e34" if warm else "#114050", "#0b101d"
    )
    d = ImageDraw.Draw(bg, "RGBA")
    for x in range(0, 1920, 80):
        for y in range(0, 1080, 80):
            d.ellipse((x - 1, y - 1, x + 1, y + 1), (245, 245, 255, 34))
    return bg


def sphere(d, x, y, r, color):
    for i in range(9):
        a = i / 10
        radius = r * (1 - a)
        cx, cy = x - 0.37 * r * a, y - 0.52 * r * a
        rgb = tuple(round(c * (0.49 + 0.51 * a) + a**4 * (255 - c)) for c in color)
        d.ellipse((cx - radius, cy - radius, cx + radius, cy + radius), rgb)


def render(name, p, t):
    _, mode, axis, tone = name.split(":")
    warm = tone == "amber"
    light = (255, 193, 93) if warm else (94, 241, 212)
    accent = (255, 111, 93) if warm else (125, 165, 255)
    image = field(warm).copy()
    d = ImageDraw.Draw(image, "RGBA")
    progress = p * p * (3 - 2 * p)
    cx, cy = 960, 458

    def point(x, y):
        if axis == "down":
            return cx + y * 1.44, cy + x * 0.54
        return cx + (-x if axis == "left" else x), cy + y

    for i in range(95):
        z = 1 + i % 4
        x = (i * 593 + z * 17 * progress) % 1920
        y = (i * 431 + sin(t * 0.5 + i) * 4 * z) % 1080
        d.ellipse((x, y, x + z, y + z), light + (38,))
    if mode == "cluster":
        # Several independent centres, each collecting a local swarm.
        for i in range(12):
            x = 285 + (i % 4) * 443 + 40 * sin(i * 19 + t * 0.35)
            y = 178 + (i // 4) * 274 + 34 * cos(i * 7 + t * 0.4)
            u = min(1, max(0, (p - 0.035 * (i % 5)) * 1.25))
            u = u * u * (3 - 2 * u)
            color = accent if i % 3 == 0 else light
            for j in range(11):
                a = j * 2.4 + i + t * 0.55
                r = (84 + j * 10) * (1 - u)
                sphere(d, x + r * cos(a), y + r * sin(a), 9 - 5 * u, color)
            sphere(d, x, y, 8 + 45 * u, color)
    elif mode in ("fall", "rise"):
        for i in range(92):
            depth = (i * 37 % 17) / 16
            u = (i * 0.618 + t * (0.16 + 0.24 * depth)) % 1
            x = 80 + (i * 443) % 1750 + 22 * sin(i + t * 1.4)
            y = -100 + 1280 * (u if mode == "fall" else 1 - u)
            color = light if i % 3 else accent
            trail = (32 + 80 * depth) * (1 if mode == "rise" else -1)
            d.line((x, y, x, y + trail), color + (65,), width=2 + int(depth * 4))
            sphere(d, x, y, 4 + 15 * depth, color)
    elif mode == "orbit":
        for r in (300, 495, 715):
            d.ellipse((cx - r, cy - 0.46 * r, cx + r, cy + 0.46 * r), outline=light + (90,), width=2)
        spheres = []
        for i, r in enumerate((300, 495, 715)):
            a = i * 2.42 + t * (1.6 - i * 0.49) * (-1 if axis == "left" else 1)
            for j in range(48):
                b = a - j * 0.012 * (-1 if axis == "left" else 1)
                x, y = cx + r * cos(b), cy + 0.46 * r * sin(b)
                d.ellipse((x - 4, y - 4, x + 4, y + 4), light + (195 - 4 * j,))
            spheres.append(
                (sin(a), cx + r * cos(a), cy + 0.46 * r * sin(a), 27 + 12 * i, accent if i == 1 else light)
            )
        for r in range(255, 93, -8):
            d.ellipse((cx - r, cy - r, cx + r, cy + r), light + (6,))
        spheres.append((0, cx, cy, 107, (255, 185, 81)))
        for _, x, y, r, color in sorted(spheres):
            sphere(d, x, y, r, color)
    elif mode == "ripple":
        for i in range(6):
            u = (i / 6 + t * 0.29) % 1
            r = 790 * u
            for j in range(4):
                a = r + j * 5
                d.ellipse(
                    (cx - a, cy - a * 0.45, cx + a, cy + a * 0.45),
                    outline=light + (round(220 * (1 - u) ** 1.3 / (j + 1)),),
                    width=5,
                )
        sphere(d, cx, cy, 23 + 6 * sin(t * 9), light)
    elif mode == "sieve":
        for j in range(-4, 5):
            d.line([point(0, 80 * j - 25), point(0, 80 * j + 25)], fill=(204, 222, 231), width=16)
        for j in range(8):
            y = (j - 3.5) * 80
            for i in range(6):
                u = (t * 0.24 + i / 6 + 0.073 * j) % 1
                x = -753 + 1506 * u
                sphere(d, *point(x, y + sin(x * 0.029 + j) * 6), 8, light)
            x = -690 + 653 * min(1, (p * 1.85 + j * 0.052))
            sphere(d, *point(x, y + 3 * sin(j + t * 3)), 25, accent)
    elif mode == "diffuse":
        for i in range(185):
            a = i * 2.39996
            r = (i / 185) ** 0.5
            spread = 1 - exp(-4 * progress)
            x = (65 + 660 * spread) * r * cos(a) + sin(t * 2 + i) * 14
            y = (45 + 310 * spread) * r * sin(a) + cos(t * 1.6 + i) * 13
            sphere(d, *point(x, y), 5 + i % 8, light if i % 3 else accent)
    else:
        for j in range(-5, 6):

            def path(u):
                k = u if mode == "diverge" else 1 - u
                return point(1480 * (u - 0.5), j * 67 * (k * k * (3 - 2 * k)))

            d.line([path(i / 90) for i in range(91)], light + (64,), 3)
            for i in range(4):
                u = (t * 0.29 + i / 4 + j * 0.037) % 1
                d.line([path(max(0, u - v * 0.003)) for v in range(16)], light + (125,), 5)
                sphere(d, *path(u), 11, accent if j % 2 else light)
        center = point(-740 if mode == "diverge" else 740, 0)
        r = 39 + 6 * sin(5 * t)
        for radius in (r * 1.8, r * 1.4, r):
            x, y = center
            d.ellipse((x - radius, y - radius, x + radius, y + radius), outline=light + (124,), width=3)
        sphere(d, *center, 30, accent)
    glow = (
        image.resize((320, 180))
        .filter(ImageFilter.GaussianBlur(3))
        .resize(image.size, Image.Resampling.BILINEAR)
    )
    return Image.blend(image, glow, 0.09)
