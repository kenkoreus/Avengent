"""Deterministic editing checks, not a factual or artistic endorsement."""

import json
import re
import subprocess
from collections import Counter

from core.exceptions import InvalidAction
from services.media.captions import improve as improve
from services.media.captions import inspect_srt as inspect_srt
from services.media.captions import timestamp as timestamp
from services.media.metrics import blur_summary as blur_summary
from services.media.metrics import motion_stats as motion_stats


def motion_samples(folder, ffmpeg):
    # Discard subtitles and progress bar, then suppress codec noise by downsampling.
    data = subprocess.run(
        [
            ffmpeg,
            "-nostdin",
            "-v",
            "error",
            "-threads",
            "3",
            "-i",
            "video.mp4",
            "-an",
            "-vf",
            "crop=iw:trunc(ih*0.75/2)*2,scale=160:68:flags=area,signalstats,metadata=print:key=lavfi.signalstats.YDIF:file=-",
            "-f",
            "null",
            "-",
        ],
        cwd=folder,
        capture_output=True,
        timeout=300,
        check=True,
    ).stdout
    return [float(x) for x in re.findall(rb"lavfi\.signalstats\.YDIF=([0-9.eE+-]+)", data)]


def audit_motion(folder, ffmpeg, fps):
    return motion_stats(motion_samples(folder, ffmpeg), fps)


def audit_detail(folder, ffmpeg):
    # Sample once per second above the caption area. Older builds may lack blurdetect.
    result = subprocess.run(
        [
            ffmpeg,
            "-nostdin",
            "-v",
            "error",
            "-threads",
            "3",
            "-i",
            "video.mp4",
            "-an",
            "-vf",
            "select='not(mod(n,30))',crop=iw:trunc(ih*0.75/2)*2:0:0,"
            "blurdetect,metadata=print:key=lavfi.blur:file=-",
            "-f",
            "null",
            "-",
        ],
        cwd=folder,
        capture_output=True,
        timeout=300,
    )
    return blur_summary(result.stdout if not result.returncode else b"")


def review_render(folder, ffmpeg, info, shots, report, *, board=None):
    audio = subprocess.run(
        [
            ffmpeg,
            "-hide_banner",
            "-nostats",
            "-nostdin",
            "-i",
            "video.mp4",
            "-vn",
            "-af",
            "volumedetect,silencedetect=noise=-45dB:d=1.5",
            "-f",
            "null",
            "-",
        ],
        cwd=folder,
        capture_output=True,
        timeout=180,
        check=True,
    ).stderr.decode("utf8", "replace")

    def volume(key):
        value = re.search(key + r": (-?[0-9.]+) dB", audio)
        if not value:
            raise InvalidAction("Không đo được âm thanh.")
        return float(value[1])

    peak = volume("max_volume")
    mean = volume("mean_volume")
    if peak <= -60:
        raise InvalidAction("Âm thanh trống hoặc quá nhỏ.")
    flags = Counter()
    if mean < -28 or mean > -12:
        flags["audio_level"] += 1
    if peak >= 0:
        flags["peak"] += 1
    for _ in re.finditer("silence_duration:", audio):
        flags["long_pause"] += 1
    from agents.production.motion import FPS

    deltas = motion_samples(folder, ffmpeg)
    for edge in report.get("transitions", []):
        cut = round(edge["at"] * FPS)
        n = edge["frames"]
        start = cut - edge["extra"] if edge["side"] == "entry" else cut - n + edge["extra"]
        segment = deltas[max(0, start) : start + n + 1]
        if segment:
            edge["peak_delta"] = round(max(segment), 3)
    stats = motion_stats(deltas, FPS)
    report["motion"] = stats
    detail = report["detail"] = audit_detail(folder, ffmpeg)
    if not detail["samples"]:
        flags["detail_unavailable"] += 1
    elif detail["soft_samples"] * 2 >= detail["samples"]:
        flags["soft_image"] += 1
    if stats["longest_static_ms"] >= 1000:
        flags["static_video"] += 1
    if stats["max_luma_delta"] > 35:
        flags["abrupt_change"] += 1
    seen = set()
    previous = None
    for row in shots:
        asset = row.get("asset") or row.get("local", {})
        identity = asset.get("file")
        if identity and identity == previous:
            flags["repeated_asset"] += 1
        elif identity and identity in seen:
            flags["reused_asset"] += 1
        if identity:
            seen.add(identity)
        previous = identity
        if row["end"] - row["start"] > 6.01:
            flags["long_hold"] += 1
    selected = report["attempts"][report["selected"]]
    score = max(0, 100 - selected["penalty"] - sum(flags.values()) * 3)
    streams = {s["codec_type"]: float(s["duration"]) for s in info["streams"]}
    report.update(
        score=score,
        quality="REVIEW" if flags or selected["penalty"] else "TECHNICAL_PASS",
        shots=len(shots),
        audio_dbfs=dict(mean=mean, peak=peak),
        av_delta_ms=round(1000 * abs(streams["audio"] - streams["video"])),
        warnings=dict(flags),
    )
    if board is not None:
        from agents.production.critic import analyze

        analyze(folder, board, report, deltas, FPS)
    (folder / "quality.json").write_text(json.dumps(report, indent=2), encoding="utf8")
    return report
