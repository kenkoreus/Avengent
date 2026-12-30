"""CFR holds with short, frame-budgeted transitions across narration boundaries."""

from PIL import Image

from core.exceptions import InvalidAction

FPS = 30


def smooth(t):
    t = max(0, min(1, t))
    return t * t * (3 - 2 * t)


def timing(rows):
    ends = [0] + [round(row["end"] * FPS) for row in rows]
    counts = [b - a for a, b in zip(ends, ends[1:])]
    if not counts or min(counts) < 1:
        raise InvalidAction("Cảnh quá ngắn để dựng.")
    # Each cut borrows equal time on both sides. Short shots retain a readable hold.
    halves = [0] + [min(9, a // 4, b // 4) for a, b in zip(counts, counts[1:])] + [0]
    return [(count - halves[i] - halves[i + 1], 2 * halves[i]) for i, count in enumerate(counts)]


def transition(old, new, t, cards):
    if isinstance(cards, str):
        # Reveal the illustration ahead of the copy. Moving masks avoid double text.
        def reveal(width, height, phase, horizontal):
            span = width if horizontal else height
            ramp = Image.new("L", (span, 1) if horizontal else (1, span))
            boundary = span * (1.18 * smooth(phase) - 0.09)
            ramp.putdata([round(255 * smooth((boundary - i + 48) / 96)) for i in range(span)])
            return ramp.resize((width, height))

        result = Image.composite(new, old, reveal(*old.size, (t - 0.09) / 0.91, False))
        box = (1080, 180, 1840, 810)
        phase = smooth(t / 0.91)
        a = old.crop(box)
        b = new.crop(box)

        # Pan the artwork in depth without moving the captions or page grid.
        def push(pic, fraction):
            inset = round(13 * fraction)
            if not inset:
                return pic
            return pic.resize(
                pic.size, Image.Resampling.BICUBIC, box=(inset, inset, pic.width - inset, pic.height - inset)
            )

        art = Image.composite(
            push(b, 1 - phase), push(a, phase), reveal(*a.size, phase, cards in ("steps", "timeline"))
        )
        result.paste(art, box)
        return result
    if not cards:
        return Image.blend(old, new, smooth(t))
    # Preserve the studio grid. Exit the old copy before revealing the next line.
    result = old.copy()
    area = (64, 175, 1064, 926)
    panel = Image.new("RGB", (1000, 751), "#0c1827")
    if t < 0.46:
        progress = smooth(t / 0.46)
        layer = panel.copy()
        layer.paste(old.crop(area), (0, -round(36 * progress)))
        panel = Image.blend(layer, panel, progress)
    else:
        progress = 1 - (1 - min(1, (t - 0.46) / 0.54)) ** 3
        layer = panel.copy()
        layer.paste(new.crop(area), (0, round(48 * (1 - progress))))
        panel = Image.blend(panel, layer, progress)
    result.paste(panel, area)
    # Keep the orbit lines stationary and roll the digits through a clipped window.
    progress = smooth((t - 0.08) / 0.8)
    box = (1070, 180, 1840, 910)
    result.paste(Image.blend(old.crop(box), new.crop(box), progress), box)
    for window in [(1320, 438, 1580, 604), (1460, 60, 1850, 145), (60, 932, 800, 1015)]:
        x, y, right, bottom = window
        height = bottom - y
        shift = round(height * progress)
        strip = Image.new("RGB", (right - x, height))
        strip.paste(old.crop(window), (0, -shift))
        strip.paste(new.crop(window), (0, height - shift))
        result.paste(strip, window)
    return result


def sequence(folder, rows, images):
    entries = []
    previous = None
    last_card = False
    for (hold, steps), (image, card) in zip(timing(rows), images, strict=True):

        def emit(pic, duration):
            name = f"img-{len(entries):05}.png"
            pic.save(folder / name, compress_level=1)
            entries.append(f"file '{name}'\noption framerate {FPS}\nduration {duration / FPS:.9f}\n")

        for j in range(steps):
            emit(transition(previous, image, (j + 1) / (steps + 1), card if card and last_card else False), 1)
        emit(image, hold)
        previous, last_card = image, card
    # The final timestamp tells fps how long to hold the last still.
    entries.append(f"file 'img-{len(entries) - 1:05}.png'\noption framerate {FPS}\n")
    (folder / "clips.txt").write_text("".join(entries), encoding="ascii")
