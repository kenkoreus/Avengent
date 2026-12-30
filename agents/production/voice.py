"""Build a sample-accurate narration from immutable script versions."""

import audioop
import json
import re
import shutil
import wave
from pathlib import Path

from infrastructure.projects import prepare_project
from services.tts.engine import DEFAULT_VOICE

RATE = 48000


def spoken(text):
    text = re.sub(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b", r"ngày \1 tháng \2 năm \3", text)
    text = re.sub(r"(\d)%", r"\1 phần trăm", text)
    names = {"AI": "ây ai", "API": "ây pi ai", "CPU": "xi pi iu", "GPU": "gi pi iu", "YouTube": "diu túp"}
    return re.sub(r"\b(AI|API|CPU|GPU|YouTube)\b", lambda m: names[m[0]], text).strip()


def plan(script):
    try:
        brief = json.loads(script)
    except ValueError:
        brief = None
    if not isinstance(brief, dict) or not brief.get("scenes"):
        return [dict(index=0, text=script.strip(), visual="")]
    return [dict(index=0, text=brief["hook"], visual=brief.get("thumbnail", ""))] + [
        dict(index=i, text=s["narration"], visual=s.get("visual", ""))
        for i, s in enumerate(brief["scenes"], 1)
    ]


def name(i):
    return f"scene_{i:03}.wav" if i else "hook.wav"


def prepare(root, job, items):
    project = prepare_project(Path(root), job["task_id"])
    audio = project / "audio"
    cache = audio / f".cache-v{job['version']}"
    cache.mkdir(exist_ok=True)
    pending = []
    for item in items:
        i = item["index"]
        if job["redo"] is not None and job["redo"] != i:
            continue
        if not (cache / f"{i:03}.wav").exists():
            pending.append(dict(index=i, text=spoken(item["text"]), voice=DEFAULT_VOICE))
    return audio, cache, pending


def normalize(source, target):
    with wave.open(str(source), "rb") as src:
        if (src.getnchannels(), src.getsampwidth(), src.getframerate()) != (1, 2, RATE):
            raise ValueError("Invalid format")
        data = src.readframes(src.getnframes())
        if len(data) != 2 * src.getnframes() or not audioop.rms(data, 2):
            raise ValueError("Invalid samples")
    factor = min(3277 / audioop.rms(data, 2), 30000 / audioop.max(data, 2), 4)
    with wave.open(str(target), "wb") as dst:
        dst.setparams((1, 2, RATE, 0, "NONE", ""))
        dst.writeframes(audioop.mul(data, 2, factor))


def mix(audio, cache, job, items, stage):
    stage.mkdir()
    clock = 0
    with wave.open(str(stage / "narration.wav"), "wb") as master:
        master.setparams((1, 2, RATE, 0, "NONE", ""))
        for item in items:
            i = item["index"]
            clip = stage / name(i)
            if job["redo"] is not None and job["redo"] != i:
                shutil.copyfile(audio / f"v{job['version'] - 1}" / clip.name, clip)
            else:
                normalize(cache / f"{i:03}.wav", clip)
            with wave.open(str(clip), "rb") as src:
                frames = src.getnframes()
                master.writeframes(src.readframes(frames))
            item.update(file=clip.name, start=clock / RATE, end=(clock + frames) / RATE)
            clock += frames
    timeline = dict(
        task=job["task_id"],
        script_version=job["script_version"],
        version=job["version"],
        voice=DEFAULT_VOICE,
        seconds=clock / RATE,
        scenes=items,
    )
    (stage / "timeline.json").write_text(json.dumps(timeline, ensure_ascii=False, indent=2), "utf8")
    return clock / RATE
