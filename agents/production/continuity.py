"""Plan mixed-media dissolves from the selected clip, never from its audio."""

import subprocess
from statistics import median

from PIL import Image, ImageChops, ImageStat

from agents.production.motion import FPS, smooth, timing


def movement(a, b):
    # Align the centre on small translations. Reject low texture and ambiguous motion.
    a, b = a.convert("L"), b.convert("L")
    box = (6, 5, a.width - 6, a.height - 5)
    ref = a.crop(box)
    if ImageStat.Stat(ref).stddev[0] < 6:
        return (0, 0)

    def error(dx, dy):
        patch = b.crop(tuple(x + y for x, y in zip(box, (dx, dy, dx, dy))))
        return ImageStat.Stat(ImageChops.difference(ref, patch)).mean[0]

    base = error(0, 0)
    score, dx, dy = min((error(x, y), x, y) for x in range(-4, 5) for y in range(-2, 3))
    return (dx, dy) if score < base * 0.85 and base > 1 else (0, 0)


def profile(binary, path, start, seconds):
    result = subprocess.run(
        [
            binary,
            "-v",
            "error",
            "-nostdin",
            "-protocol_whitelist",
            "file",
            "-f",
            "matroska",
            "-threads",
            "2",
            "-ss",
            str(start),
            "-t",
            str(seconds),
            "-i",
            str(path),
            "-an",
            "-vf",
            "fps=6,scale=96:54",
            "-frames:v",
            "36",
            "-pix_fmt",
            "rgb24",
            "-f",
            "rawvideo",
            "pipe:1",
        ],
        capture_output=True,
        check=True,
        timeout=12,
    )
    size = 96 * 54 * 3
    data = result.stdout
    frames = [Image.frombytes("RGB", (96, 54), data[i : i + size]) for i in range(0, len(data), size)]
    if len(frames) < 4:
        return None

    def edge(group):
        shifts = [movement(a, b) for a, b in zip(group, group[1:])]
        rgb = [round(median(channel)) for channel in zip(*(ImageStat.Stat(f).mean for f in group))]
        return dict(rgb=rgb, dx=median(x for x, y in shifts), dy=median(y for x, y in shifts))

    return dict(entry=edge(frames[:4]), exit=edge(frames[-4:]))


def plan(shots, videos, binary):
    schedule = timing(shots)
    assets = {round(s * FPS): (path, duration, offset, peak) for path, s, duration, offset, peak in videos}
    edges = {}
    for i, shot in enumerate(shots):
        first = round(shot["start"] * FPS)
        if first not in assets:
            continue
        path, duration, offset, peak = assets[first]
        if abs(shot["end"] - shot["start"] - duration) > 0.04:
            continue
        try:
            sample = profile(binary, path, offset, duration)
        except (ValueError, OSError, subprocess.SubprocessError):
            continue
        if not sample:
            continue
        for j, side in ((i, "entry"), (i + 1, "exit")):
            if not 0 < j < len(shots):
                continue
            other = shots[j - 1 if side == "entry" else j]
            if other.get("media_kind") == "video":
                continue
            edge = sample[side]
            speed = max(abs(edge["dx"]), abs(edge["dy"]))
            frames = min(schedule[j][1] // 2, 5 if peak >= 12 or speed >= 2 else 8)
            if frames < 3:
                continue
            # Only borrow real frames when present and no internal cut is detected.
            extra = 0
            available = offset if side == "entry" else (shot.get("source_seconds") or 0) - offset - duration
            half = min(frames, 6)
            if available >= half / FPS:
                from services.media.vision import peak_change

                begin = offset - half / FPS if side == "entry" else offset + duration - 0.18
                try:
                    if peak_change(path.read_bytes(), half / FPS + 0.18, begin) <= 25:
                        extra = half
                        frames = half * 2
                except (ValueError, OSError, subprocess.SubprocessError):
                    pass
            edge.update(side=side, frames=frames, extra=extra, at=shots[j]["start"])
            edges[round(edge["at"] * FPS)] = edge
            shots[j]["blend_edge"] = edge
    return edges


def bridge(pic, edge, u, graphic):
    # Only adjust the illustrated layer, never the source footage or subtitles.
    if not graphic:
        return pic
    x, y = edge["dx"], edge["dy"]
    weight = smooth(u if edge["side"] == "entry" else 1 - u)
    if weight == 0:
        return pic
    if x or y:
        direction = -1 if edge["side"] == "entry" else 1
        w, h = pic.size
        pad = 0.019 * weight
        left = w * pad * (1 + direction * x / 4)
        top = h * pad * (1 + direction * y / 2)
        pic = pic.resize(
            pic.size,
            Image.Resampling.BICUBIC,
            box=(left, top, left + w * (1 - 2 * pad), top + h * (1 - 2 * pad)),
        )
    # Match channel averages gently; cap correction for high-contrast cuts.
    current = pic.resize((1, 1), Image.Resampling.BOX).getpixel((0, 0))
    shifts = [round(weight * max(-14, min(14, (b - a) * 0.25))) for a, b in zip(current, edge["rgb"])]
    return pic.point([min(255, max(0, i + v)) for v in shifts for i in range(256)])
