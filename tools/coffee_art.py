"""Text-free artwork for the coffee short. No production keyword rules."""

from math import cos, pi, sin

from PIL import ImageDraw

from agents.production.motion_art import backdrop, dot, ease, line


def bean(d, x, y, r, pale=False):
    colors = (
        ("#8b6933", "#d3b064", "#fce2a6", "#ffedc7") if pale else ("#39191a", "#69321e", "#a15529", "#db9250")
    )
    for i, c in enumerate(colors[:3]):
        d.ellipse((x - r * 0.72 + i * r * 0.035, y - r, x + r * 0.72 - i * r * 0.09, y + r - i * r * 0.08), c)
    points = [(x + sin(i * 0.22) * r * 0.09, y + i * r * 0.039) for i in range(-21, 22)]
    line(d, [(u + r * 0.04, v) for u, v in points], colors[3], max(2, int(r * 0.09)))
    line(d, points, colors[0], max(1, int(r * 0.065)))


def cherry(d, p, t):
    x, y = 940 + 32 * ease(p), 455
    for direction in (-1, 1):
        for i in range(3):
            a = direction * (0.38 + i * 0.35 + 0.026 * sin(t + i))
            length = 660 - i * 52
            start = (x, y - 178)
            tip = (x + length * sin(a), y - 178 - length * cos(a) * 0.44 + i * 110)
            u, v = tip[0] - start[0], tip[1] - start[1]
            for side, c in [(-1, "#356453"), (1, "#1f483a")]:
                edge = [
                    (
                        start[0] + u * j / 40 - side * v * 0.26 * sin(pi * j / 40),
                        start[1] + v * j / 40 + side * u * 0.19 * sin(pi * j / 40),
                    )
                    for j in range(41)
                ]
                d.polygon(edge, c)
            line(d, [start, tip], "#88a562", 3)
    for i in range(2):
        cx = x - 278 + i * 540
        dot(d, cx, y + 40, 140, "#6c1d26")
        dot(d, cx - 9, y + 29, 129, "#b62d2a")
        dot(d, cx - 26, y + 5, 102, "#d9422c")
        d.arc((cx - 110, y - 79, cx + 51, y + 85), 201, 266, "#ff9966", 10)
    dot(d, x, y, 243, "#632424")
    dot(d, x, y - 10, 228, "#f05335")
    dot(d, x - 17, y - 32, 194, "#ed382c")
    d.arc((x - 174, y - 184, x + 127, y + 140), 201, 254, "#ffa27d", 17)
    u = ease((p - 0.23) / 0.47)
    if u > 0.001:
        dot(d, x, y, 204 * u, "#ffd395")
        dot(d, x, y, 184 * u, "#9f4e29")
        for sign in [-1, 1]:
            bean(d, x + sign * 79 * u, y, 111 * u, True)


def mill(d, p, t):
    for j in range(9):
        x = 960 + (j % 3 - 1) * 108
        y = ((p * 755 + j * 141) % 610) - 160
        if y < 365:
            bean(d, x, y, 62)
    for j in range(2):
        x = 766 + 388 * j
        for i in range(20):
            a = i * pi / 10 + t * (1 if not j else -1)
            d.polygon(
                [
                    (x + r * cos(a + b), 395 + r * sin(a + b))
                    for r, b in [(153, -0.1), (181, -0.07), (181, 0.07), (153, 0.1)]
                ],
                "#c88847",
            )
        for r, c in [(159, "#643529"), (147, "#eebb77"), (134, "#a45e34"), (48, "#57352b"), (34, "#ecb46b")]:
            dot(d, x, 395, r, c)
        for i in range(6):
            a = i * pi / 3 + t * (1 if not j else -1)
            line(
                d,
                [(x + 60 * cos(a), 395 + 60 * sin(a)), (x + 117 * cos(a + 0.21), 395 + 117 * sin(a + 0.21))],
                "#663b27",
                15,
            )
    for i in range(160):
        v = (i * 0.618 + t * 0.85) % 1
        x = 960 + (24 + v * 210) * sin(i * 33.1)
        y = 450 + v * v * 326
        dot(d, x, y, 3 + i % 6, ("#ffbd75", "#cb7247", "#94512b")[i % 3])
    d.rounded_rectangle((622, 762, 1298, 794), 16, "#f1c58b")


def filter_bed(d, p, t):
    d.rounded_rectangle((588, 232, 1332, 578), 45, "#bd8753")
    d.rounded_rectangle((602, 245, 1318, 564), 36, "#332427")
    for i in range(760):
        x = 620 + (i * 173) % 680
        y = 320 + (i * 79) % 223
        dot(d, x, y, 5 + i % 9, ("#b76536", "#e99852", "#754029", "#804122")[i % 4])
    for j in range(13):
        for i in range(14):
            v = (i / 14 + t * 0.31 + j * 0.147) % 1
            y = 100 + v * 636
            x = 630 + j * 55 + sin(v * 23 + j) * 9
            dot(d, x, y, 6 + v * 3, "#abe0dc" if y < 348 else "#ffb45d")
    for i in range(4):
        d.rounded_rectangle((545, 136 + i * 22, 1375, 146 + i * 22), 5, "#daa876")
    d.rounded_rectangle((564, 754, 1356, 787), 14, "#efb164")


def render(name, p, t, variant):
    image = backdrop("#151e20", "#462520").copy()
    d = ImageDraw.Draw(image, "RGBA")
    for r in range(680, 0, -18):
        dot(d, 960, 460, r, (230, 134, 57, 3))
    for i in range(74):
        dot(d, (i * 631 + 10 * sin(i + t)) % 1920, (i * 439 - t * 14) % 1080, 1 + i % 4, (245, 205, 141, 40))
    {"fruit": cherry, "mill": mill, "filter": filter_bed}[name](d, p, t)
    return image
