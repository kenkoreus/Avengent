"""Layered 1080p typography and procedural artwork, evaluated at the audio clock."""

import math
import re
from functools import lru_cache

from PIL import Image, ImageDraw, ImageOps

from agents.production import motion_art
from agents.production.motion import smooth
from agents.production.visual import font

SIZE = (1920, 1080)
PALETTES = {
    "question": ("#0c0f2f", "#40389b", "#9affea", "#c1b2ff"),
    "steps": ("#241018", "#933b26", "#ffdb91", "#ff8b61"),
    "timeline": ("#001f21", "#09625d", "#daff74", "#59ebca"),
    "contrast": ("#1a0e27", "#6e2352", "#ff997b", "#bda6ff"),
    "focus": ("#091628", "#144881", "#7ff0fc", "#86abff"),
    "detail": ("#0a201e", "#306133", "#e5ff93", "#77ebad"),
}


@lru_cache(maxsize=48)
def face(size, bold=True):
    return font(size, bold)


def mix(a, b, t):
    return tuple(round(x + (y - x) * t) for x, y in zip(rgb(a), rgb(b), strict=True))


@lru_cache(maxsize=256)
def rgb(color):
    return bytes.fromhex(color[1:])


def disc(draw, x, y, r, color):
    draw.ellipse((x - r, y - r, x + r, y + r), fill=color)


def balanced(title, max_width=930):
    words = title.split()
    for size in range(126, 53, -6):
        f = face(size)
        widths = [f.getlength(w) for w in words]
        if max(widths, default=0) > max_width:
            continue
        gaps = f.getlength(" ")
        best = {len(words): (0, [])}
        for i in reversed(range(len(words))):
            choices = []
            length = 0
            for j in range(i, len(words)):
                length += widths[j] + (gaps if j > i else 0)
                if length > max_width:
                    break
                cost, tail = best[j + 1]
                choices.append((cost + (max_width - length) ** 2, [" ".join(words[i : j + 1])] + tail))
            best[i] = min(choices)
        lines = best[0][1]
        if len(lines) <= 4 and size * 1.18 * len(lines) < 532:
            return lines, f
    from agents.production.graphics import wrap

    return wrap(title)


def label(text, f, color):
    left, t, r, b = f.getbbox(text)
    image = Image.new("RGBA", (r - left + 8, b - t + 8))
    ImageDraw.Draw(image).text((4 - left, 4 - t), text, font=f, fill=color)
    return image


@lru_cache(maxsize=6)
def stage(layout):
    dark, shade, accent, _ = PALETTES[layout]
    img = Image.new("RGB", SIZE, dark)
    haze = Image.radial_gradient("L").resize((1850, 1850))
    img.paste(ImageOps.colorize(haze, shade, dark, whitepoint=171), (500, -450))
    d = ImageDraw.Draw(img)
    for i in range(3):
        x = 108 + i * 16
        d.polygon([(x, 111), (x + 13, 111), (x + 26, 81), (x + 13, 81)], fill=accent)
    d.text((184, 75), "A V E N G E N T", font=face(29), fill="#f8f7f1")
    for x in range(1060, 1840, 46):
        for y in range(167, 817, 46):
            disc(d, x, y, 1, mix(dark, accent, 0.22))
    return img


def sculpture(layout, t, p, years, variant=False, *, textless=False):
    """Draw an antialiased moving illustration in its own coordinate space."""
    dark, shade, a, b = PALETTES[layout]
    canvas = Image.new("RGBA", (1440, 1260))
    d = ImageDraw.Draw(canvas)
    cx, cy = 720, 635
    if variant and layout in ("focus", "detail", "question", "steps", "contrast"):
        # A routed diagram for sequences, object inspection and comparisons.
        if layout == "steps":
            points = [(260, 880), (720, 630), (1180, 380)]
        elif layout == "contrast":
            points = [(390, 620), (1050, 620)]
        else:
            points = [(cx, cy)]
        for i, (x, y) in enumerate(points):
            u = smooth((p - i * 0.12) / 0.28)
            if i:
                px, py = points[i - 1]
                d.line((px, py, px + (x - px) * u, py + (y - py) * u), fill=b, width=8)
        for i, (x, y) in enumerate(points):
            u = smooth((p - i * 0.12) / 0.28)
            radius = (130 if len(points) == 3 else 213 if len(points) == 2 else 330) * u
            if radius < 4:
                continue
            hue = b if i % 2 else a
            disc(d, x, y, radius, dark)
            for ring in range(3):
                r = radius + ring * 24
                angle = t * (44 + ring * 12) * (-1 if ring % 2 else 1) + i * 60
                d.arc(
                    (x - r, y - r, x + r, y + r),
                    angle,
                    angle + 285,
                    fill=mix(shade, hue, 1 - ring * 0.3),
                    width=9 - ring * 2,
                )
                disc(d, x + r * math.cos(math.radians(angle)), y + r * math.sin(math.radians(angle)), 9, hue)
            if layout == "question" and not textless:
                d.text((x, y), "?", anchor="mm", font=face(max(1, int(radius))), fill="white")
            elif layout == "steps":
                disc(d, x, y, 24 * u, hue)
            else:
                for j in range(12):
                    angle = j * math.pi / 6 + t * 0.42
                    r = radius * (0.48 + 0.13 * math.sin(t * 2 + j * 0.52 + i))
                    disc(d, x + r * math.cos(angle), y + r * math.sin(angle), u * (8 + j), hue)
                disc(d, x, y, radius * 0.17, "white")
    elif layout == "steps":
        # Exploded isometric stack, arriving in three overlapping waves.
        for i in range(3):
            u = smooth((p - i * 0.105) / 0.48)
            y = cy + 185 - i * 164 + int(140 * (1 - u) + 26 * math.sin(t * 2.4 + i))
            w = 374 + 55 * u
            corners = [(cx - w, y), (cx, y - 180), (cx + w, y), (cx, y + 180)]
            for dy in range(46, 0, -4):
                d.polygon([(x, v + dy) for x, v in corners], fill=mix(dark, b, 0.32 + i * 0.18))
            d.polygon(corners, fill=mix(shade, a, 0.20 + 0.37 * i), outline=a, width=4)
            for j in range(1, 6):
                v = j / 6
                d.line(
                    (cx - w * v, y - 180 * (1 - v), cx + w * (1 - v), y + 180 * v),
                    fill=mix(shade, a, 0.32 + 0.31 * i),
                    width=3,
                )
            disc(d, cx, y + 204, 7, a)
    elif layout == "timeline":
        d.line((125, cy, 1310, cy), fill=b, width=4)
        for i in range(23):
            x = 145 + i * 52
            h = 50 if i % 5 == 1 else 22
            d.line((x, cy - h, x, cy + h), fill=a, width=3)
        k = smooth((p - 0.1) / 0.8)
        disc(d, 265 + 903 * k, cy, 32, a)
        for i, year in enumerate(years[:2]):
            f = face(198)
            x = 480 + 420 * i
            y = cy + (-210 if not i else 210)
            d.text((x, y), year, anchor="mm", font=f, fill=a if not i else "white")
        if not years:
            for i in range(4):
                disc(d, 270 + i * 296, cy, 56, b)
    else:
        # Perspective-projected wire sculpture, with each ring lit by its depth.
        for i in range(60):
            u = i / 59
            angle = u * math.tau
            phase = t * 0.95 + angle
            if layout == "contrast":
                side = -1 if i < 30 else 1
                theta = (i % 30) / 29 * math.pi
                x = cx + side * (210 + 70 * math.cos(t * 1.5))
                y = cy + side * 56 * math.sin(t * 1.5)
                rx = 265 * math.cos(theta + t * 0.45)
                ry = 330
                tilt = side * 0.42
                hue = a if side < 0 else b
            elif layout == "focus":
                x = cx - 555 + 1110 * u
                y = cy + 96 * math.sin(phase * 1.9)
                h = 42 + (160 + 128 * math.sin(phase * 2.6)) * math.sin(u * math.pi)
                d.rounded_rectangle((x - 6, y - h, x + 6, y + h), 6, fill=mix(a, b, u))
                continue
            elif layout == "detail":
                x = cx + 142 * math.cos(angle + t * 0.38)
                y = cy + 142 * math.sin(angle + t * 0.38)
                rx = 210 + 74 * math.sin(phase * 3)
                ry = 352
                tilt = angle + t * 0.38
                hue = b if i % 3 else a
            else:
                x = cx + 265 * math.cos(angle + t * 0.25)
                y = cy + 242 * math.sin(angle + t * 0.25)
                rx = 186 + 52 * math.sin(phase * 3)
                ry = 123 + 55 * math.cos(phase * 2)
                tilt = angle + t * 0.55
                hue = a
            color = mix(shade, hue, 0.32 + 0.68 * (0.5 + 0.5 * math.sin(phase * 2)))
            co, si = math.cos(tilt), math.sin(tilt)
            pts = [(x + rx * vx * co - ry * vy * si, y + rx * vx * si + ry * vy * co) for vx, vy in CIRCLE]
            d.line(pts, fill=color, width=4)
        if layout == "question" and not textless:
            d.text((cx, cy - 26), "?", anchor="mm", font=face(285), fill="white")
    return canvas.resize((720, 630), Image.Resampling.BILINEAR)


CIRCLE = [(math.cos(i * math.tau / 88), math.sin(i * math.tau / 88)) for i in range(89)]


def camera_box(p, index, layout, duration):
    """Ease into the focal point. Keep the whole crop inside the overscan."""
    p = max(0, min(1, p))
    u = 0.36 * p + 0.64 * smooth(p)
    if index % 2:
        u = 1 - u
    strength = min(1, duration / 3.5)
    u = 0.5 + (u - 0.5) * strength
    scale = 1 - (0.16 if layout == "detail" else 0.09) * u
    w, h = 1080 * scale, 1080 * (665 / 850) * scale
    x = (1540 - w) * (0.37 + 0.26 * u)
    y = (1250 - h) * (0.53 - 0.07 * u + 0.022 * math.sin(math.pi * u))
    return x, y, x + w, y + h


class GraphicSequence:
    """Rotate illustrations per layout so alternating scripts do not lock to parity."""

    def __init__(self):
        self.seen = {}
        self.last_center = -4

    def next_style(self, layout, index):
        count, first = self.seen.get(layout, (0, index % 2))
        self.seen[layout] = (count + 1, first)
        center = layout in ("focus", "detail") and count % 4 == 2 and index - self.last_center >= 3
        if center:
            self.last_center = index
        return bool((first + count) % 2), center


@lru_cache(maxsize=6)
def clean_stage(layout):
    dark, shade, _, _ = PALETTES[layout]
    haze = Image.radial_gradient("L").resize((1920, 1440)).crop((0, 180, 1920, 1260))
    return ImageOps.colorize(haze, shade, dark, whitepoint=210)


def focus_point(pic):
    """Weighted local contrast approximates subject position without a face detector."""
    from PIL import ImageChops, ImageFilter

    gray = pic.convert("L").resize((96, 54))
    detail = ImageChops.difference(gray, gray.filter(ImageFilter.GaussianBlur(2))).resize((16, 9))
    mass = x = y = 0
    for j in range(9):
        for i in range(16):
            w = detail.getpixel((i, j)) ** 2
            x += w * (i + 0.5) / 16
            y += w * (j + 0.5) / 9
            mass += w
    if mass < 144:
        return 0.5, 0.5
    return tuple(max(0.15, min(0.85, v / mass)) for v in (x, y))


def photo_box(p, focus, duration, fitted):
    # Minimum jerk easing, zero velocity and acceleration at both ends.
    u = p * p * p * (10 + p * (-15 + 6 * p))
    fx, fy = focus
    zoom = (0.035 if fitted else 0.06) * min(1, duration / 5) * u
    x, y = 1920 * zoom * fx, 1080 * zoom * fy
    return x, y, x + 1920 * (1 - zoom), y + 1080 * (1 - zoom)


def full_frame(picture):
    """Keep portrait assets intact against a defocused extension of their own edges."""
    from PIL import ImageFilter

    source = picture.convert("RGB")
    ratio = source.width / source.height
    if 1.30 <= ratio <= 2.35 and source.width >= 1280 and source.height >= 720:
        return ImageOps.fit(source, SIZE, method=Image.Resampling.LANCZOS)
    bg = ImageOps.fit(source, (320, 180)).filter(ImageFilter.GaussianBlur(12)).resize(SIZE)
    scale = min(1.5, SIZE[0] / source.width, SIZE[1] / source.height)
    inset = source.resize(tuple(max(1, round(d * scale)) for d in source.size), Image.Resampling.LANCZOS)
    bg.paste(inset, ((1920 - inset.width) // 2, (1080 - inset.height) // 2))
    return bg


class Composition:
    def __init__(self, shot, index, total, picture=None, *, sequence=None, textless=False):
        self.motif = motion_art.motif(shot) if textless and picture is None else None
        self.motion_span = shot.get("motion_span") if self.motif else None
        self.start = shot["start"]
        self.layout = shot["layout"]
        self.transition = shot.get("motion", {}).get("transition")
        _, _, accent, _ = PALETTES[self.layout]
        self.accent = accent
        self.index = index
        self.variant, self.centered = (
            (sequence or GraphicSequence()).next_style(self.layout, index)
            if picture is None
            else (False, False)
        )
        self.total = total
        self.duration = shot["end"] - shot["start"]
        self.textless = textless
        if textless:
            self.photo = full_frame(picture) if picture is not None else None
            self.focus = focus_point(self.photo) if self.photo else (0.5, 0.5)
            self.small_source = picture is not None and (picture.width <= 1280 or picture.height <= 720)
            self.fitted = picture is not None and not 1.30 <= picture.width / picture.height <= 2.35
            return
        self.bg = stage(self.layout).copy()
        self.years = re.findall(r"\b[12]\d{3}\b", shot["title"])
        self.dates = []
        if self.layout == "timeline" and len(self.years) == 2 and picture is None:
            self.dates = [
                label(y, face(226), c) for y, c in zip(self.years, ("#fcfbf6", accent), strict=True)
            ]
        self.photo = (
            ImageOps.fit(picture.convert("RGB"), (1540, 1250), method=Image.Resampling.LANCZOS)
            if picture
            else None
        )
        if self.photo:
            horizontal = Image.new("L", (1480, 1))
            horizontal.putdata([int(255 * smooth((x - 100) / 820)) for x in range(1480)])
            self.mask = horizontal.resize((1480, 1080))
            vertical = Image.new("L", (1, 1080))
            vertical.putdata(
                [
                    round(255 * (1 - 0.91 * smooth((y - 700) / 340)) * (0.38 + 0.62 * smooth(y / 190)))
                    for y in range(1080)
                ]
            )
            from PIL import ImageChops, ImageFilter

            # The defocused background and sharp inset are separate camera planes.
            self.bokeh = ImageOps.fit(self.photo, (396, 300)).filter(ImageFilter.GaussianBlur(8))
            self.window = Image.new("L", (850, 665))
            ImageDraw.Draw(self.window).rounded_rectangle((0, 0, 849, 664), radius=48, fill=255)
            self.shadow = Image.new("L", (976, 799))
            self.shadow.paste(self.window, (63, 67))
            self.shadow = self.shadow.filter(ImageFilter.GaussianBlur(24)).point(lambda a: a * 0.65)

            self.mask = ImageChops.multiply(self.mask, vertical.resize(self.mask.size))

        title = shot["title"].strip()
        self.mirror = (
            not self.centered
            and not self.photo
            and self.layout not in ("timeline", "question")
            and index % 3 == 1
        )
        lines, f = balanced(
            title[:1].upper() + title[1:], 860 if self.photo else 1420 if self.centered else 930
        )
        self.lines = [
            label(line, f, accent if i == len(lines) - 1 else "#fcfbf6") for i, line in enumerate(lines)
        ]
        self.step = int(f.size * 1.19)
        d = ImageDraw.Draw(self.bg)
        d.text((1808, 77), f"{index + 1:02}   /   {total:02}", font=face(31), anchor="ra", fill="#e6edf4")
        d.line((110, 838, 1810, 838), fill="#566277", width=2)

    def animated(self, seconds):
        start, end = self.motion_span
        elapsed = max(0, min(end - start, seconds - start))
        return motion_art.render(self.motif, elapsed / (end - start), elapsed, False)

    def frame(self, p):
        p = max(0, min(1, p))
        t = self.duration * p
        if self.textless:
            if self.photo is not None:
                if self.small_source:
                    return self.photo.copy()
                box = photo_box(p, self.focus, self.duration, self.fitted)
                return self.photo.resize(SIZE, Image.Resampling.BICUBIC, box=box)
            if self.motion_span:
                return self.animated(self.start + t)
            if self.motif:
                return motion_art.render(self.motif, p, t, self.variant)
            image = clean_stage(self.layout).copy()
            art = sculpture(self.layout, t, p, [], self.variant, textless=True)
            shift = motion_art.camera(p, 0.38) * (-1 if self.index % 2 else 1)
            w = round(1070 + 80 * motion_art.ease(p))
            art = art.resize((w, round(w * 7 / 8)), Image.Resampling.BILINEAR)
            image.paste(art, (round((1920 - w) / 2 + shift), (1080 - art.height) // 2), art)
            return image
        image = self.bg.copy()
        d = ImageDraw.Draw(image)
        if self.photo:
            u = 0.36 * p + 0.64 * smooth(p)
            bx = 5 + 15 * (1 - u if self.index % 2 == 0 else u)
            bg = self.bokeh.resize((1480, 1080), Image.Resampling.BILINEAR, box=(bx, 14, bx + 370, 284))
            image.paste(bg, (440, 0), self.mask)
            box = camera_box(p, self.index, self.layout, self.duration)
            pic = self.photo.resize((850, 665), Image.Resampling.BICUBIC, box=box)
            # Anchor the matte. Both camera planes move at subpixel precision.
            x, y = 1022, 159
            image.paste("#050b15", (x - 63, y - 54, x + 913, y + 745), self.shadow)
            image.paste(pic, (x, y), self.window)
            d.rounded_rectangle((x, y, x + 849, y + 664), radius=48, outline=self.accent, width=2)
            d.rounded_rectangle((1620, 64, 1832, 132), radius=30, fill="#081424")
            d.text(
                (1808, 77),
                f"{self.index + 1:02}   /   {self.total:02}",
                font=face(31),
                anchor="ra",
                fill="#e6edf4",
            )
            d.line((110, 838, 1810, 838), fill="#617181", width=2)
        elif self.centered:
            # Open horizontal space for a centered headline. Animate only the margins.
            for side in (-1, 1):
                for k in range(7):
                    x = 960 + side * (776 + 23 * k)
                    h = round(38 + 155 * (0.5 + 0.5 * math.sin(t * 2.3 + k * 0.63)) * smooth(p * 6))
                    d.rounded_rectangle(
                        (x - 5, 475 - h, x + 5, 475 + h),
                        radius=5,
                        fill=mix(PALETTES[self.layout][0], self.accent, 0.85 - 0.1 * k),
                    )
            reach = round(118 * smooth(p * 4))
            d.line((960 - reach, 192, 960 + reach, 192), fill=self.accent, width=6)
        elif self.dates:
            # A measured timeline with only the years in the approved title.
            k = smooth((p - 0.1) / 0.8)
            for j in range(61):
                x = 120 + j * 28
                h = 44 if j % 10 == 0 else 18 if j % 2 == 0 else 10
                d.line((x, 660 - h, x, 660 + h), fill=self.accent if j / 60 <= k else "#6e9393", width=4)
            d.line((120, 660, 120 + round(1680 * k), 660), fill=self.accent, width=6)
            disc(d, 120 + 1680 * k, 660, 17, self.accent)
            for j, layer in enumerate(self.dates):
                u = smooth((p - 0.18 * j) / 0.25)
                cx = 476 if not j else 1444
                y = 413 + round(74 * (1 - u))
                alpha = layer.getchannel("A").point(lambda a: round(a * u))
                image.paste(layer, (cx - layer.width // 2, y - layer.height // 2), alpha)
            x = 908 + round(80 * k)
            d.line((x - 50, 413, x + 50, 413), fill=self.accent, width=9)
            d.line([(x + 20, 383), (x + 50, 413), (x + 20, 443)], fill=self.accent, width=9)
        else:
            art = sculpture(self.layout, t, p, self.years, self.variant)
            x = 1092 + round(63 * (1 - smooth(p * 3.6)))
            y = 164 + round(14 * math.sin(t * 1.3))
            image.paste(art, (x - 1000 if self.mirror else x, y), art)
        for i, layer in enumerate([] if self.dates else self.lines):
            phase = min(1, (t + 0.05 - i * min(0.07, self.duration * 0.06)) / min(0.60, self.duration * 0.32))
            u = 1 - (1 - max(0, phase)) ** 4
            if u <= 0:
                continue
            y = round(503 + (i - (len(self.lines) - 1) / 2) * self.step - layer.height / 2)
            delta = round((1 - u) * layer.height)
            piece = layer if not delta else layer.crop((0, 0, layer.width, layer.height - delta))
            left = (1920 - piece.width) // 2 if self.centered else 865 if self.mirror else 107
            image.paste(piece, (left, y + delta), piece)
        x = 110 + round(1700 * (self.index + p) / self.total)
        d.line((110, 838, x, 838), fill=self.accent, width=5)
        disc(d, x, 838, 6, self.accent)
        return image


def sweep(old, new, t, accent, reverse=False):
    # A tilted leading edge conceals the change of layers. No dip to black.
    if t <= 0:
        return old
    if t >= 1:
        return new
    width, height = old.size
    # Sample a tilted shutter at low resolution, then interpolate its soft edge.
    # The shutter spans more than one frame of travel at peak velocity.
    edge = 1.52 * smooth(t) - 0.26
    mask = Image.new("L", (192, 108))
    mask.putdata(
        [
            round(255 * smooth(0.5 + (edge - (x + 0.5) / 192 - 0.20 * ((y + 0.5) / 108 - 0.5)) / 0.32))
            for y in range(108)
            for x in range(192)
        ]
    )
    if reverse:
        mask = ImageOps.mirror(mask)
    mask = mask.resize((width, height), Image.Resampling.BILINEAR)
    result = Image.composite(new, old, mask)
    # A translucent accent follows the moving edge without hard white flashes.
    glow = mask.point([round(42 * (4 * v * (255 - v) / 65025) ** 3) for v in range(256)])
    result.paste(accent, (0, 0, width, height), glow)
    return result


def cut(old, new, t, composition, index):
    motif = getattr(composition, "motif", None)
    if motif in ("sky", "rail", "route"):
        # Follow lateral travel. A feathered front keeps the incoming layer in motion.
        if t <= 0:
            return old
        if t >= 1:
            return new
        mask = Image.new("L", (256, 1))
        center = motion_art.ease(t) * 1.48 - 0.24
        mask.putdata([round(255 * smooth((center - i / 255 + 0.24) / 0.48)) for i in range(256)])
        if motif == "sky":
            mask = ImageOps.mirror(mask)
        return Image.composite(new, old, mask.resize(old.size, Image.Resampling.BILINEAR))
    if motion_art.diagrams.valid(motif) or motif in ("leaf", "branch", "mix", "sound"):
        return Image.blend(old, new, motion_art.ease(t))
    if getattr(composition, "transition", None) == "dissolve":
        return Image.blend(old, new, smooth(t))
    if composition.layout in ("question", "timeline", "contrast"):
        return sweep(old, new, t, composition.accent, index % 2 == 0)
    width, height = old.size
    if composition.photo:
        # A broad, feathered reveal across the photograph, always forward.
        x = round((width + 480) * smooth(t)) - 240
        mask = Image.new("L", (width, 1))
        mask.putdata([round(255 * smooth((i - width + x + 200) / 400)) for i in range(width)])
        return Image.composite(new, old, mask.resize(old.size))
    # A continuous rising front replaces the hard steps between adjacent strips.
    mask = Image.new("L", (96, 54))
    mask.putdata(
        [
            round(255 * smooth((1.6 * smooth(t) - (53 - y) / 53 - 0.24 * smooth(x / 95)) / 0.36))
            for y in range(54)
            for x in range(96)
        ]
    )
    return Image.composite(new, old, mask.resize(old.size, Image.Resampling.BILINEAR))


def frames(rows, compositions):
    from agents.production.motion import FPS, timing

    clock = 0

    def sample(scene, p):
        if isinstance(getattr(scene, "motion_span", None), list):
            return scene.animated(clock / FPS)
        return scene.frame(p)

    schedule = timing(rows)
    previous = None
    old_span = 1
    for i, ((hold, steps), current) in enumerate(zip(schedule, compositions, strict=True)):
        outgoing = schedule[i + 1][1] if i + 1 < len(schedule) else 0
        span = max(1, steps + hold + outgoing - 1)
        edge = rows[i].get("blend_edge")
        for j in range(steps):
            if edge:
                from agents.production.continuity import bridge

                u = j / max(1, steps - 1)
                if edge["side"] == "entry":
                    layer = sample(previous, 1 - (steps - j - 1) / old_span)
                    graphic = rows[i - 1]["media_kind"] == "graphic"
                else:
                    layer = sample(current, j / span)
                    graphic = rows[i]["media_kind"] == "graphic"
                yield bridge(layer, edge, u, graphic)
                clock += 1
                continue
            after = sample(current, j / span)
            if isinstance(getattr(current, "motion_span", None), list) and current.motion_span == getattr(
                previous, "motion_span", None
            ):
                yield after
            else:
                before = sample(previous, 1 - (steps - j - 1) / old_span)
                yield cut(before, after, (j + 1) / (steps + 1), current, i)
            clock += 1
        for j in range(hold):
            yield sample(current, (steps + j) / span)
            clock += 1
        previous = current
        old_span = span
