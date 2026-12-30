"""Build a bounded review reel without modifying the master."""

import os
import re
import tempfile
from pathlib import Path

from agents.production.editor import binary, run
from agents.production.quality import timestamp
from core.exceptions import InvalidAction


def segments(duration, captions=""):
    if duration <= 0:
        raise InvalidAction("Video không có thời lượng hợp lệ.")
    if duration <= 40:
        return [(0.0, duration)]
    marks = sorted({timestamp(t) / 1000 for t in re.findall(r"(?m)^(\d{2}:\d{2}:\d{2},\d{3}) -->", captions)})

    def snap(t):
        return min((x for x in marks if abs(x - t) <= 1.5), key=lambda x: abs(x - t), default=t)

    # Each excerpt stays in its own quarter, even with dense or broken subtitles.
    width = min(8, duration / 4 - 3)
    result = []
    for i in range(4):
        start = (duration - width) * i / 3
        a = 0.0 if not i else snap(start)
        b = duration if i == 3 else snap(start + width)
        result.append((round(a, 3), round(b, 3)))
    return result


def encode(folder, parts, rate, target):
    cmd = [binary("ffmpeg"), "-v", "error", "-nostdin", "-y", "-filter_complex_threads", "2"]
    filters = []
    for i, (a, b) in enumerate(parts):
        cmd += ["-threads", "2", "-ss", str(a), "-t", f"{b - a:.3f}", "-i", "video.mp4"]
        filters.extend(
            [
                f"[{i}:v]scale=854:480:flags=lanczos,setsar=1,setpts=PTS-STARTPTS[v{i}]",
                f"[{i}:a]asetpts=PTS-STARTPTS,afade=t=in:d=0.025,afade=t=out:st={max(0, b - a - 0.035):.3f}:d=0.035[a{i}]",
            ]
        )
    inputs = "".join(f"[v{i}][a{i}]" for i in range(len(parts)))
    filters.append(f"{inputs}concat=n={len(parts)}:v=1:a=1[v][a]")
    run(
        folder,
        *cmd,
        "-filter_complex",
        ";".join(filters),
        "-map",
        "[v]",
        "-map",
        "[a]",
        "-c:v",
        "libx264",
        "-threads",
        "4",
        "-preset",
        "veryfast",
        "-pix_fmt",
        "yuv420p",
        "-b:v",
        str(rate),
        "-maxrate",
        str(rate),
        "-bufsize",
        str(rate * 2),
        "-c:a",
        "aac",
        "-b:a",
        "96k",
        "-movflags",
        "+faststart",
        str(target),
    )


def preview(folder, limit, *, srt=None):
    folder = Path(folder).resolve()
    movie = folder / "video.mp4"
    source = movie.stat()
    if source.st_size <= limit:
        return movie
    srt = srt or folder / "voice.srt"
    clip = folder / "review-reel.mp4"
    newest = max(source.st_mtime_ns, srt.stat().st_mtime_ns if srt.is_file() else 0)
    if clip.is_file() and clip.stat().st_mtime_ns >= newest and 0 < clip.stat().st_size <= limit:
        return clip
    duration = float(
        run(
            folder,
            binary("ffprobe"),
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=duration",
            "-of",
            "csv=p=0",
            "video.mp4",
        )
    )
    parts = segments(duration, srt.read_text("utf-8-sig") if srt.is_file() else "")
    rate = min(1600000, int(limit * 8 * 0.88 / sum(b - a for a, b in parts)) - 96000)
    with tempfile.TemporaryDirectory(dir=folder) as temp:
        path = Path(temp) / "reel.mp4"
        for _ in range(2):
            if rate < 140000:
                break
            encode(folder, parts, rate, path)
            size = path.stat().st_size
            if 0 < size <= limit:
                os.replace(path, clip)
                return clip
            rate = int(rate * 0.65)
    raise InvalidAction("Không thể tạo bản xem thử trong giới hạn tệp. Xem video.mp4 cục bộ.")
