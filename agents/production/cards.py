"""Local 16:9 chapter cards and photo framing."""

import os
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

from core.exceptions import InvalidAction


def font(size, bold=False):
    path = Path(os.getenv("WINDIR", "C:/Windows")) / "Fonts" / ("arialbd.ttf" if bold else "arial.ttf")
    return ImageFont.truetype(str(path) if path.exists() else "DejaVuSans.ttf", size)


def frame(folder, row, title, line, total, target):
    n = row["scene"]
    if row["asset"]:
        with Image.open(folder / row["asset"]["file"], formats=["PNG", "JPEG"]) as src:
            if src.width * src.height > 30000000:
                raise InvalidAction("Ảnh quá lớn. Chọn ảnh khác.")
            pic = ImageOps.fit(ImageOps.exif_transpose(src).convert("RGB"), (2304, 1296))
    else:
        pic = Image.new("RGB", (2304, 1296), "#0a172c")
        draw = ImageDraw.Draw(pic)
        accent = ["#55e0d0", "#ffbf72", "#b2aeff"][(n - 1) % 3]
        for i in range(19):
            r = 100 + i * 46
            draw.ellipse((1940 - r, 490 - r, 1940 + r, 490 + r), outline="#1c3854", width=3)
        draw.text((1590, 255), f"{n:02}", font=font(390, True), fill=accent)
        draw.rounded_rectangle((210, 225, 300, 240), 7, fill=accent)
        draw.text((215, 285), title[:55], font=font(42), fill=accent)
        words = line.strip().split()
        lines = [""]
        face = font(79, True)
        for word in words:
            candidate = (lines[-1] + " " + word).strip()
            if draw.textlength(candidate, font=face) > 1250:
                if len(lines) == 4:
                    lines[-1] = lines[-1].rstrip(".,") + "…"
                    break
                lines.append(word)
            else:
                lines[-1] = candidate
            if word.endswith((".", "?", "!")) and len(" ".join(lines)) > 28:
                break
        draw.multiline_text((210, 417), "\n".join(lines), font=face, spacing=23, fill="#f5f7ff")
        draw.text((1600, 738), f"AVENGENT    /    {n:02} OF {total:02}", font=font(34, True), fill="white")
    pic.save(target, quality=93)
