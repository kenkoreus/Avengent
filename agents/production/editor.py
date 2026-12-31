"""Local H.264 production. Render into a unique directory and publish only after probing."""

import json
import os
import shutil
import subprocess
from pathlib import Path
from uuid import uuid4

from agents.production.artifacts import record
from agents.production.cards import frame
from agents.production.motion import FPS, sequence
from agents.production.quality import review_render
from agents.production.recording import narration
from agents.production.storyboard import save, storyboard
from core.config import ROOT
from core.exceptions import InvalidAction
from services.media.captions import improve


def video_options(height=1080):
    """Single-pass average bitrate target, with headroom for motion."""
    target, peak = {1080: (10, 12), 1440: (16, 24)}[height]
    return [
        "-c:v",
        "libx264",
        "-threads",
        "4",
        "-preset",
        "fast",
        "-pix_fmt",
        "yuv420p",
        "-b:v",
        f"{target}M",
        "-maxrate",
        f"{peak}M",
        "-bufsize",
        f"{peak * 2}M",
    ]


# Cover the canvas when possible. Centre smaller clips without excessive enlargement.
VIDEO_FIT = (
    "scale=w='trunc(iw*min(1.5,max(1920/iw,1080/ih))/2)*2':"
    "h='trunc(ih*min(1.5,max(1920/iw,1080/ih))/2)*2':flags=lanczos,"
    "crop=min(iw\\,1920):min(ih\\,1080),pad=1920:1080:(ow-iw)/2:(oh-ih)/2:color=0x0a172c"
)


def binary(name):
    path = shutil.which(name)
    if os.name != "nt" and not path:
        raise InvalidAction(f"Missing {name} on PATH")
    path = path or next((ROOT / "data/bin").glob(f"*/bin/{name}.exe"), None)
    if not path:
        bundled = ROOT / ".venv/Lib/site-packages/static_ffmpeg/bin/win32" / f"{name}.exe"
        if bundled.is_file():
            return str(bundled)
    if not path:
        raise InvalidAction(f"Thiếu {name}. Kiểm tra PATH hoặc data/bin.")
    return str(path)


def run(folder, *args):
    result = subprocess.run(args, cwd=folder, capture_output=True, timeout=900)
    if result.returncode:
        (folder / "error.txt").write_bytes(result.stderr[-4000:])
        raise InvalidAction(f"Dựng video thất bại. Xem {folder.name}/error.txt.")
    return result.stdout


def stream_frames(folder, frames, *args):
    """Pipe RGB to FFmpeg with bounded memory. Never leave an encoder on cancellation."""
    import threading

    error = folder / "error.txt"
    with (
        error.open("wb") as stderr,
        subprocess.Popen(
            args, cwd=folder, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=stderr
        ) as process,
    ):
        watchdog = threading.Timer(1800, process.kill)
        watchdog.start()
        try:
            for picture in frames:
                if picture.mode != "RGB" or picture.size != (1920, 1080):
                    raise InvalidAction("Khung hình không đúng kích thước.")
                process.stdin.write(picture.tobytes())
            process.stdin.close()
            if process.wait() != 0:
                raise InvalidAction(f"FFmpeg lỗi. Xem {folder.name}/error.txt.")
        except BrokenPipeError as exc:
            raise InvalidAction(f"FFmpeg dừng sớm. Xem {folder.name}/error.txt.") from exc
        finally:
            watchdog.cancel()
            if process.poll() is None:
                process.kill()
    error.unlink(missing_ok=True)


def compose(folder, shots, source, project, credits, textless=True):
    from PIL import Image

    from agents.production.kinetic import Composition, GraphicSequence

    sequence = GraphicSequence()

    for i, row in enumerate(shots):
        asset = row.get("asset")
        if asset:
            credits.append(
                " · ".join(
                    str(asset.get(k, ""))
                    for k in ("title", "author", "credit", "attribution", "source", "license", "license_url")
                )
                + " (crop, camera motion)"
            )
            path = source / asset["file"]
        elif row.get("local", {}).get("credit", {}).get("license", "generated") != "generated":
            from agents.production.visual import source_for

            license_info = row["local"]["credit"]
            pic, credit = source_for(project / "visuals/assets", license_info)
            if credit["sha256"] != license_info["sha256"]:
                raise InvalidAction("Ảnh cục bộ đã thay đổi. Hãy tạo lại hình.")
            credits.append(
                " · ".join(credit[k] for k in ("creator", "source", "license")) + " (crop, camera motion)"
            )
            yield Composition(row["design"], i, len(shots), pic, textless=textless)
            continue
        else:
            yield Composition(row["design"], i, len(shots), sequence=sequence, textless=textless)
            continue
        if asset.get("origin") == "library":
            import hashlib

            if (
                path.resolve().parent != source.resolve()
                or path.stat().st_size > 8000000
                or hashlib.sha256(path.read_bytes()).hexdigest() != path.stem
            ):
                raise InvalidAction("Ảnh thư viện đã thay đổi.")
        with Image.open(path, formats=["PNG", "JPEG"]) as img:
            from PIL import ImageOps

            if img.width * img.height > 30000000:
                raise InvalidAction("Ảnh quá lớn.")
            scene = Composition(row["design"], i, len(shots), ImageOps.exif_transpose(img), textless=textless)
        yield scene


def render(
    store,
    projects,
    actor,
    key,
    music=None,
    *,
    scratch=None,
    production_id=None,
    replacement=None,
    highlight=True,
    word_sync=False,
    effects=False,
    textless=True,
    burn_captions=True,
):
    args = store, projects, actor, key
    source, board = storyboard(*args)
    if replacement:
        if not scratch:
            raise InvalidAction("Cần thư mục thử riêng.")
        scene, shot, asset = replacement
        row = board["scenes"][scene - 1]
        if "graphic_motif" in asset:
            from agents.production.diagrams import valid

            design = row["shots"][shot - 1]
            selected = row["asset"] if shot == 1 else design.get("selected")
            motif = asset["graphic_motif"]
            if (
                not valid(motif)
                or selected
                or not row.get("local", {}).get("shots")
                or row["local"]["credit"]["license"] != "generated"
                or design.get("motion_span")
                or design.get("engine") != "kinetic-1"
                or (design.get("asset") or {}).get("strategy") != "graphic"
            ):
                raise InvalidAction("Không thể thay đồ họa này.")
            design["graphic_review"] = dict(
                initial=design.get("motif"), selected=motif, reason="narrated_action"
            )
            design["motif"] = motif
        elif shot == 1:
            row["asset"] = asset
        else:
            row["shots"][shot - 1]["selected"] = asset
    project = source.parents[2]
    audio = project / "audio" / source.parent.name / source.name / "voice.wav"
    task = store.get(key)
    rows = board["scenes"]
    if "audio_version" in board:
        audio = project / "audio" / f"v{board['audio_version']}" / "narration.wav"
        lines = [row["text"] for row in rows]
    else:
        lines = narration(task["script"])
    base = project / "renders" / source.parent.name / source.name
    folder = (scratch or base) / uuid4().hex[:12]
    folder.mkdir(parents=True)
    ff = [binary("ffmpeg"), "-hide_banner", "-loglevel", "error", "-nostdin", "-y"]
    probe = binary("ffprobe")
    save(folder / "storyboard.json", board)
    captions, report = improve(rows, lines)
    (folder / "voice.srt").write_text(captions, encoding="utf-8")
    credits = []

    def cuts():
        for row in rows:
            if row.get("local", {}).get("shots"):
                for j, shot in enumerate(row["shots"]):
                    yield dict(
                        row,
                        asset=row["asset"] if j == 0 else shot.get("selected"),
                        start=shot["start"],
                        end=shot["end"],
                        local=dict(row["local"], file=shot["file"]),
                        style=shot["layout"],
                        design=shot,
                    )
            else:
                yield row

    shots = [dict(cut) for cut in cuts()]

    videos = []
    media_counts = dict(video=0, photo=0, graphic=0)
    for shot in shots:
        asset = shot.get("asset")
        if asset:
            kind = "video" if asset.get("kind") == "video" else "photo"
        elif shot.get("local", {}).get("credit", {}).get("license", "generated") != "generated":
            kind = "photo"
        else:
            kind = "graphic"
        shot["media_kind"] = kind
        media_counts[kind] += 1
    report["media"] = media_counts
    report["selections"] = [
        dict(
            start=s["start"],
            end=s["end"],
            kind=s["asset"].get("kind", "image"),
            origin=s["asset"].get("origin", "commons"),
            source=s["asset"].get("source", ""),
            source_start=s["asset"].get("source_start", 0),
            windows_checked=s["asset"].get("windows_checked", 1),
            method=s["asset"].get("selection", "CLIP" if s["asset"].get("vision") else "metadata"),
            vision=s["asset"].get("vision"),
            detail=s["asset"].get("detail"),
        )
        for s in shots
        if s.get("asset")
    ]
    for row in shots:
        media = row.get("asset") or {}
        if media.get("kind") != "video":
            continue
        import hashlib
        import re

        row["source_seconds"] = media.get("seconds", 0)
        row["asset"] = None
        name = media["file"]
        if not re.fullmatch(r"[0-9a-f]{64}\.webm", name) or len(videos) >= 3:
            raise InvalidAction("Giới hạn ba WebM hợp lệ mỗi video.")
        path = source / name
        if (
            path.resolve().parent != source.resolve()
            or path.stat().st_size > 8_000_000
            or hashlib.sha256(path.read_bytes()).hexdigest() != path.stem
        ):
            raise InvalidAction("WebM đã thay đổi.")
        offset = media.get("source_start", 0)
        duration = min(row["end"] - row["start"], 6)
        if (
            not isinstance(offset, (int, float))
            or not 0 <= offset <= 120
            or (offset and offset + duration > media.get("seconds", 0) + 0.04)
        ):
            raise InvalidAction("Mốc video nguồn không hợp lệ.")
        videos.append(
            (path.resolve(), row["start"], duration, offset, media.get("detail", {}).get("max_luma_delta", 0))
        )
        row_credit = " · ".join(
            media.get(k, "")
            for k in ("title", "author", "credit", "attribution", "source", "license", "license_url")
        )
        credits.append(row_credit + " (cropped, excerpt, audio removed)")

    def images():
        from PIL import Image

        for row in shots:
            line = lines[row["scene"] - 1]
            asset = row["asset"]
            if asset:
                credits.append(
                    " · ".join(
                        str(asset.get(k, ""))
                        for k in (
                            "title",
                            "author",
                            "credit",
                            "attribution",
                            "source",
                            "license",
                            "license_url",
                        )
                    )
                    + " (crop, dissolve)"
                )
            if not asset and "local" in row:
                local = row["local"]
                credit = local["credit"]
                credits.append(" · ".join(credit.get(k, "") for k in ("creator", "source", "license")))
                path = project / "visuals" / "cache" / Path(local["file"]).name
                with Image.open(path) as image:
                    yield image.convert("RGB"), row.get("style") or credit.get("license") == "generated"
            else:
                frame(source, row, task["topic"], line, len(rows), folder / "input.png")
                with Image.open(folder / "input.png") as image:
                    yield image.convert("RGB").resize((1920, 1080), Image.Resampling.LANCZOS), False

    kinetic = all(row.get("design", {}).get("engine") == "kinetic-1" for row in shots)
    if textless and not kinetic:
        from agents.production.director import classify

        for shot in shots:
            layout, _ = classify(shot.get("text", ""), "")
            shot["design"] = dict(start=shot["start"], end=shot["end"], layout=layout)
        kinetic = True
    report["visual_mode"] = "textless" if textless else "titles"
    report["burn_captions"] = burn_captions
    from agents.production.continuity import plan

    edges = plan(shots, videos, ff[0]) if kinetic and videos else {}
    report["transitions"] = list(edges.values())
    if kinetic:
        from agents.production.kinetic import frames

        output = frames(shots, compose(folder, shots, source, project, credits, textless))
        cmd = [
            *ff,
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "-s",
            "1920x1080",
            "-framerate",
            str(FPS),
            "-i",
            "pipe:0",
        ]
    else:
        sequence(folder, shots, images())
        cmd = [*ff, "-f", "concat", "-safe", "0", "-i", "clips.txt"]
    cmd += ["-i", str(audio.resolve())]
    filters = []
    video_label = "base"
    filters.append(f"[0:v]fps={FPS},trim=end_frame={round(rows[-1]['end'] * FPS)},format=yuv420p[base]")
    for i, (path, start, duration, offset, peak) in enumerate(videos, 1):
        # Extend the outgoing clip under the next dissolve so a graphics layer
        # cannot flash through two adjacent video shots.
        first = round(start * FPS)
        last = round((start + duration) * FPS)
        total = round(rows[-1]["end"] * FPS)
        # Shorten dissolves on fast motion to reduce ghosting between moving subjects.
        fade = min(5 if peak >= 12 else 9, max(1, (last - first) // 4))
        lead = min(fade, first)
        adjacent = i < len(videos) and round(videos[i][1] * FPS) == last
        tail = 0 if adjacent else min(fade, total - last)
        pre = edges.get(first, {}).get("extra", 0)
        post = edges.get(last, {}).get("extra", 0)
        if first in edges:
            lead = pre
        if last in edges:
            tail = post
        length = last - first + lead + tail
        fades = ""
        if first in edges:
            fades += f",fade=t=in:s=0:n={edges[first]['frames']}:alpha=1"
        if last in edges:
            n = edges[last]["frames"]
            fades += f",fade=t=out:s={length - n}:n={n}:alpha=1"
        if lead and not pre:
            fades += f",fade=t=in:s=0:n={lead}:alpha=1"
        if tail and not post:
            fades += f",fade=t=out:s={length - tail}:n={tail}:alpha=1"
        cmd += [
            "-protocol_whitelist",
            "file",
            "-f",
            "matroska",
            "-threads",
            "2",
            "-ss",
            str(offset - pre / FPS),
            "-t",
            str(duration + (pre + post) / FPS),
            "-i",
            str(path),
        ]
        filters.append(
            f"[{i + 1}:v:0]fps={FPS},{VIDEO_FIT},setsar=1,trim=end_frame={last - first + pre + post},"
            f"tpad=start_mode=clone:start={lead - pre}:stop_mode=clone:stop={length},trim=end_frame={length},"
            f"setpts=PTS-STARTPTS,format=yuva420p{fades},setpts=PTS+{first - lead}[asset{i}]"
        )
        filters.append(
            f"[{video_label}][asset{i}]overlay=eof_action=pass:repeatlast=0:enable='between(n,{first - lead},{last + tail - 1})'[mix{i}]"
        )
        video_label = f"mix{i}"
    if highlight and kinetic:
        from agents.production.emphasis import highlighted

        aligned = {}
        if word_sync:
            from agents.production.alignment import align

            aligned, state = align(captions, audio)
            report["word_sync"] = dict(
                status=state,
                matched=len(aligned),
                grouped=sum(any(j - i > 1 for _, _, i, j in groups) for groups in aligned.values()),
                total=len(captions.strip().split("\n\n")),
            )
            (folder / "alignment.json").write_text(
                json.dumps(dict(unit="relative_centiseconds", cues=aligned)), encoding="utf8"
            )
        styled, phrases = highlighted(captions, audio, aligned)
        (folder / "voice.ass").write_text(styled, encoding="utf8")
        report["highlight"] = dict(
            method="whisper_vi" if aligned else "estimated_phrase_energy", phrases=phrases
        )
    if not burn_captions:
        filters.append(f"[{video_label}]null[out]")
    elif highlight and kinetic:
        filters.append(f"[{video_label}]subtitles=voice.ass[out]")
    else:
        filters.append(
            f"[{video_label}]subtitles=voice.srt:force_style='FontName=Arial,FontSize=15,Outline=1,MarginV=12'[out]"
        )
    sound = "1:a"
    layers = []
    if music:
        cmd += ["-stream_loop", "-1", "-i", str(music.resolve())]
        filters.append(f"[{len(videos) + 2}:a]volume=0.10[m]")
        layers.append("[m]")
        credits.append("Music: " + music.name)
    if effects:
        from agents.production.effects import whooshes

        count = whooshes(folder / "effects.wav", shots)
        report["effects"] = dict(count=count)
        if count:
            cmd += ["-i", "effects.wav"]
            layers.append(f"[{len(videos) + 2 + len(layers)}:a]")
    if layers:
        filters.append(
            "[1:a]"
            + "".join(layers)
            + f"amix=inputs={1 + len(layers)}:duration=first:normalize=0,alimiter=limit=0.84:level=0:latency=1[a]"
        )
        sound = "[a]"
    cmd += [
        "-filter_complex_threads",
        "3",
        "-filter_complex",
        ";".join(filters),
        "-map",
        "[out]",
        "-map",
        sound,
    ]
    cmd += [
        *video_options(),
        "-c:a",
        "aac",
        "-b:a",
        "160k",
        "-movflags",
        "+faststart",
        "video.mp4",
    ]
    if kinetic:
        stream_frames(folder, output, *cmd)
    else:
        run(folder, *cmd)
    (folder / "effects.wav").unlink(missing_ok=True)
    (folder / "credits.txt").write_text(
        "\n".join(dict.fromkeys(credits)) or "Local title cards", encoding="utf8"
    )
    info = json.loads(run(folder, probe, "-v", "error", "-show_streams", "-of", "json", "video.mp4"))
    streams = {s["codec_type"]: s for s in info["streams"]}
    video = streams.get("video", {})
    if (video.get("width"), video.get("height")) != (1920, 1080) or any(
        abs(float(streams.get(k, {}).get("duration", -1)) - rows[-1]["end"]) > 0.15
        for k in ("video", "audio")
    ):
        raise InvalidAction("Video sai kích thước hoặc lệch thời lượng.")
    review_render(folder, ff[0], info, shots, report, board=board)
    save(folder / "probe.json", info)
    record(folder, key, board["version"], board.get("audio_version", board["revision"]), "video", folder.name)
    for path in folder.glob("img-*.png"):
        path.unlink()
    (folder / "input.png").unlink(missing_ok=True)
    (folder / "clips.txt").unlink(missing_ok=True)
    if not scratch:
        if storyboard(*args)[1] != board:
            raise InvalidAction("Nguồn đã thay đổi trong lúc dựng. Hãy dựng lại.")
        if production_id:
            save(folder / "production.json", {"id": production_id})
        save(base / "current.json", {"id": folder.name, "status": "pending"})
    return folder
