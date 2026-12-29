"""Local H.264 production. Render into a unique directory and publish only after probing."""
import json
import shutil
import subprocess
from pathlib import Path
from uuid import uuid4

from agents.production.cards import frame
from agents.production.storyboard import save, storyboard
from agents.production.subtitle import subtitles
from agents.production.voice import narration
from core.config import ROOT
from core.exceptions import InvalidAction


def binary(name):
    path = shutil.which(name) or next((ROOT / "data/bin").glob(f"*/bin/{name}.exe"), None)
    if not path:
        raise InvalidAction(f"Thiếu {name}. Kiểm tra PATH hoặc data/bin.")
    return str(path)


def run(folder, *args):
    result = subprocess.run(args, cwd=folder, capture_output=True, timeout=900)
    if result.returncode:
        (folder / "error.txt").write_bytes(result.stderr[-4000:])
        raise InvalidAction(f"Dựng video thất bại. Xem {folder.name}/error.txt.")
    return result.stdout


def render(store, projects, actor, key, music=None, *, scratch=None):
    args = store, projects, actor, key
    source, board = storyboard(*args)
    project = source.parents[2]
    audio = project / "audio" / source.parent.name / source.name / "voice.wav"
    task = store.get(key)
    lines = narration(task["script"])
    rows = board["scenes"]
    base = project / "renders" / source.parent.name / source.name
    folder = (scratch or base) / uuid4().hex[:12]
    folder.mkdir(parents=True)
    ff = [binary("ffmpeg"), "-hide_banner", "-loglevel", "error", "-nostdin", "-y"]
    probe = binary("ffprobe")
    save(folder / "storyboard.json", board)
    (folder / "voice.srt").write_text(subtitles(rows, lines), encoding="utf-8")
    clips = []
    credits = []
    last = 0
    for row, line in zip(rows, lines, strict=True):
        n = row["scene"]
        asset = row["asset"]
        if asset:
            credits.append(" · ".join(str(asset.get(k, "")) for k in
                           ("title", "author", "credit", "attribution", "source", "license", "license_url"))
                           + " (crop, pan, zoom)")
        frame(source, row, task["topic"], line, len(rows), folder / "input.jpg")
        stop = round(row["end"] * 25)
        count = stop - last
        if count < 1:
            raise InvalidAction("Cảnh quá ngắn để dựng.")
        last = stop
        zoom = f"1.02+0.06*on/{count}" if n % 2 else f"1.08-0.06*on/{count}"
        fade = min(6, count // 3)
        filters = (f"zoompan=z='{zoom}':x='(iw-iw/zoom)*on/{count}':y='(ih-ih/zoom)/2':"
                   f"d={count}:s=1920x1080:fps=25,format=yuv420p")
        if fade:
            filters += f",fade=in:0:{fade},fade=out:{count-fade}:{fade}"
        name = f"scene-{n}.mp4"
        run(folder, *ff, "-i", "input.jpg", "-vf", filters, "-c:v", "libx264",
            "-preset", "veryfast", "-threads", "4", "-crf", "19", name)
        clips.append(f"file '{name}'")
    (folder / "clips.txt").write_text("\n".join(clips), encoding="ascii")
    cmd = [*ff, "-f", "concat", "-i", "clips.txt", "-i", str(audio.resolve())]
    if music:
        cmd += ["-stream_loop", "-1", "-i", str(music.resolve()), "-filter_complex",
                "[2:a]volume=0.10[m];[1:a][m]amix=inputs=2:duration=first:normalize=0,alimiter[a]",
                "-map", "0:v", "-map", "[a]"]
        credits.append("Music: " + music.name)
    else:
        cmd += ["-map", "0:v", "-map", "1:a"]
    (folder / "credits.txt").write_text("\n".join(credits) or "Local title cards", encoding="utf-8")
    run(folder, *cmd, "-vf", "subtitles=voice.srt:force_style='FontName=Arial,FontSize=16,Outline=1,MarginV=18'",
        "-c:v", "libx264", "-threads", "4", "-preset", "veryfast", "-crf", "20",
        "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", "video.mp4")
    info = json.loads(run(folder, probe, "-v", "error", "-show_streams", "-of", "json", "video.mp4"))
    streams = {s["codec_type"]: s for s in info["streams"]}
    video = streams.get("video", {})
    if (video.get("width"), video.get("height")) != (1920, 1080) or any(
            abs(float(streams.get(k, {}).get("duration", -1)) - rows[-1]["end"]) > 0.15
            for k in ("video", "audio")):
        raise InvalidAction("Video sai kích thước hoặc lệch thời lượng.")
    save(folder / "probe.json", info)
    for row in rows:
        (folder / f"scene-{row['scene']}.mp4").unlink()
    (folder / "input.jpg").unlink()
    (folder / "clips.txt").unlink()
    if not scratch:
        if storyboard(*args)[1] != board:
            raise InvalidAction("Nguồn đã thay đổi trong lúc dựng. Hãy dựng lại.")
        save(base / "current.json", {"id": folder.name, "status": "pending"})
    return folder
