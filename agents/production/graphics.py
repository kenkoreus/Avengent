"""Text-safe editorial cards. All measurements refer to 1920x1080."""

from functools import lru_cache

from PIL import Image, ImageDraw, ImageOps

from agents.production.visual import font

STYLE = {
    "focus": ("#80edd7", "#153842"),
    "detail": ("#f8bd74", "#493329"),
    "question": ("#bcaaff", "#332e54"),
    "steps": ("#84ceff", "#163a55"),
    "timeline": ("#ffd58a", "#42362e"),
    "contrast": ("#ff9b9b", "#46293a"),
}


@lru_cache(maxsize=8)
def base(layout):
    accent, shade = STYLE[layout]
    mask = Image.radial_gradient("L").resize((1920, 1080))
    bg = ImageOps.colorize(mask, shade, "#081426")
    d = ImageDraw.Draw(bg)
    d.text((110, 77), "A V E N G E N T    /    S T U D I O", font=font(30, True), fill=accent)
    d.line((110, 161, 1810, 161), fill="#435068", width=2)
    return bg


def wrap(title):
    for size in range(108, 35, -6):
        face = font(size, True)
        lines = [""]
        for word in title.split():
            candidate = (lines[-1] + " " + word).strip()
            if lines[-1] and face.getlength(candidate) > 925:
                lines.append(word)
            else:
                lines[-1] = candidate
        if len(lines) <= 4 and all(face.getlength(line) <= 925 for line in lines):
            return lines, face
    # Languages without word boundaries or a single long token.
    return [title[i : i + 14] for i in range(0, 56, 14) if title[i : i + 14]], font(50, True)


def draw_shot(shot, index, total, picture=None):
    layout = shot["layout"]
    color, shade = STYLE[layout]
    bg = base(layout).copy()
    d = ImageDraw.Draw(bg)
    d.text((1800, 74), f"{index + 1:02}   /   {total:02}", font=font(34, True), fill="#cbdbea", anchor="ra")
    d.rounded_rectangle((110, 256, 208, 266), 5, fill=color)
    title = shot["title"]
    lines, face = wrap(title[:1].upper() + title[1:])
    step = round(face.size * 1.23)
    for i, line in enumerate(lines):
        d.text(
            (106, 525 + (i - len(lines) / 2) * step),
            line,
            font=face,
            fill=color if i == len(lines) - 1 else "#f8fbff",
        )
    d.rectangle((110, 828, 1810, 832), fill="#394861")
    d.rectangle((110, 828, 110 + round(1700 * (index + 1) / total), 832), fill=color)
    if picture is not None:
        tile = ImageOps.fit(picture.convert("RGB"), (680, 540), method=Image.Resampling.LANCZOS)
        mask = Image.new("L", tile.size)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, 679, 539), 40, fill=255)
        bg.paste(tile, (1120, 225), mask)
        return bg
    x, y = 1460, 500

    def ring(cx, cy, r, fill=None, stroke=color, width=4):
        d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=fill, outline=stroke, width=width)

    if layout == "contrast":
        ring(x - 118, y, 183, shade)
        ring(x + 118, y, 183, None, "#d6efff")
        d.line((x, y - 205, x, y + 205), fill="#fefefe", width=4)
    elif layout in ("steps", "timeline"):
        points = (
            [(1210, 640), (1450, 490), (1690, 340)]
            if layout == "steps"
            else [(1210, 500), (1450, 500), (1690, 500)]
        )
        d.line(points, fill=color, width=7)
        for i, (cx, cy) in enumerate(points):
            ring(cx, cy, 64, color if i == index % 3 else shade)
            d.text(
                (cx, cy - 4),
                str(i + 1),
                font=font(49, True),
                anchor="mm",
                fill=shade if i == index % 3 else "white",
            )
    else:
        for r in (175, 222, 266):
            ring(x, y, r, None, "#486078", 2)
        ring(x + 222, y, 13, color)
        if layout == "question":
            d.text((x, y - 22), "?", font=font(237, True), fill=color, anchor="mm")
        elif layout == "detail":
            ring(x - 18, y - 18, 91, None, color, 17)
            d.line((x + 42, y + 42, x + 133, y + 133), fill=color, width=19)
        else:
            for a in range(4):
                d.arc((x - 137, y - 137, x + 137, y + 137), a * 90 + 7, a * 90 + 82, fill=color, width=13)
            ring(x, y, 38, color)
    return bg
