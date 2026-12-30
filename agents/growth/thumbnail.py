"""Generate an original typographic cover locally."""

from PIL import Image, ImageDraw

from agents.production.cards import font


def cover(title, path):
    canvas = Image.new("RGB", (1280, 720), "#10182c")
    d = ImageDraw.Draw(canvas)
    for i in range(28):
        r = 38 + i * 15
        d.ellipse((1100 - r, 260 - r, 1100 + r, 260 + r), outline="#274361", width=2)
    for x, y, r in [(1060, 220, 88), (1150, 390, 43), (948, 422, 24)]:
        d.ellipse((x - r, y - r, x + r, y + r), fill="#56e6c9")
    d.rounded_rectangle((80, 78, 148, 91), 6, fill="#56e6c9")
    d.text((165, 67), "AVENGENT", font=font(29, True), fill="#56e6c9")
    for size in range(104, 23, -4):
        face = font(size, True)
        lines = [""]
        for word in title.split():
            candidate = (lines[-1] + " " + word).strip()
            if d.textlength(candidate, font=face) > 803:
                lines.append(word)
            else:
                lines[-1] = candidate
        if len(lines) <= 4 and all(d.textlength(s, font=face) <= 803 for s in lines):
            break
    for i, line in enumerate(lines):
        d.text(
            (76, 376 + (i - (len(lines) - 1) / 2) * size * 1.18),
            line,
            anchor="lm",
            font=face,
            fill="#f8fafc" if i == 0 else "#b8ccff",
        )
    canvas.save(path, quality=94)
