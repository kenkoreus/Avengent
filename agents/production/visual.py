"""Offline storyboard assets. Only local files explicitly listed by the operator."""

import hashlib
import json
import math
import re
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

from agents.production.artifacts import record
from core.runtime import font_file
from infrastructure.projects import prepare_project

SIZE = (1920, 1080)
PALETTE = ("#80edcf", "#ffc981", "#9ebaff", "#ffaeaa")


def font(size, bold=False):
    return ImageFont.truetype(font_file(bold=bold, ui=True), size)


def source_for(folder, entry):
    if entry is None:
        return None, dict(license="generated", source="AVENGENT local graphics")
    name = entry["file"]
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,100}\.(png|jpe?g|webp)", name, re.I):
        raise ValueError("Asset name")
    if entry["license"] not in ("owned", "CC0-1.0", "CC-BY-4.0") or not all(
        isinstance(entry.get(k), str) and entry[k].strip() for k in ("creator", "source")
    ):
        raise ValueError("Missing license")
    path = folder / name
    if path.resolve().parent != folder.resolve() or path.stat().st_size > 16_000_000:
        raise ValueError("Asset path or size")
    data = path.read_bytes()
    from io import BytesIO

    with Image.open(BytesIO(data), formats=["PNG", "JPEG", "WEBP"]) as im:
        if im.width * im.height > 24000000:
            raise ValueError("Asset too large")
        image = ImageOps.exif_transpose(im).convert("RGB")
    return image, dict(
        file=name,
        creator=entry["creator"],
        license=entry["license"],
        source=entry["source"],
        sha256=hashlib.sha256(data).hexdigest(),
        changes="scaled to fit",
    )


def headline(text):
    words = text.split()
    for size in (84, 74, 64, 54):
        face = font(size, True)
        lines = [""]
        for word in words:
            current = (lines[-1] + " " + word).strip()
            if face.getlength(current) > 925:
                lines.append(word)
            else:
                lines[-1] = current
        if len(lines) <= 7 and all(face.getlength(x) <= 925 for x in lines):
            return lines, face
    lines = lines[:7]
    for i, line in enumerate(lines):
        while face.getlength(line + "…") > 925:
            line = line[:-1]
        lines[i] = line + ("…" if line != lines[i] or i == len(lines) - 1 else "")
    return lines, face


def card(scene, picture):
    index = scene["index"]
    color = PALETTE[index % len(PALETTE)]
    frame = Image.new("RGB", SIZE, "#0c1827")
    d = ImageDraw.Draw(frame)
    d.text((110, 84), "AVENGENT    /    STUDIO", font=font(32, True), fill=color)
    d.line((110, 169, 1810, 169), fill="#35455a", width=2)
    d.text((1810, 85), f"{scene['start']:06.1f} s", anchor="ra", font=font(32), fill="#b3c2cd")
    lines, face = headline(scene["text"])
    step = int(face.size * 1.35)
    y = 540 - step * len(lines) // 2
    for line in lines:
        d.text((110, y), line, font=face, fill="#f9f8f1")
        y += step
    if picture:
        tile = ImageOps.contain(picture, (730, 720), Image.Resampling.LANCZOS)
        frame.paste(tile, (1450 - tile.width // 2, 540 - tile.height // 2))
    else:
        for radius in (180, 242, 313):
            d.ellipse((1450 - radius, 540 - radius, 1450 + radius, 540 + radius), outline="#34465c", width=3)
            angle = index + radius * 0.03
            x, y = 1450 + radius * math.cos(angle), 540 + radius * math.sin(angle)
            d.ellipse((x - 16, y - 16, x + 16, y + 16), fill=color)
        d.text((1450, 520), f"{index:02}", anchor="mm", font=font(188, True), fill=color)
    d.text((110, 950), "MỞ ĐẦU" if not index else f"CẢNH   /   {index:02}", font=font(30, True), fill=color)
    return frame


def plan_job(root, job):
    from agents.production.director import direct

    project = prepare_project(Path(root), job["task_id"])
    timeline = json.loads((project / "audio" / f"v{job['version']}" / "timeline.json").read_text("utf8"))
    from agents.production.storyboard import save

    digest = hashlib.sha256(json.dumps(timeline, sort_keys=True).encode()).hexdigest()
    from agents.production.pacing import pauses

    audio = project / "audio" / f"v{job['version']}" / "narration.wav"
    stamp = audio.stat() if audio.is_file() else None
    identity = f"{stamp.st_size}-{stamp.st_mtime_ns}" if stamp else "silent"
    checkpoint = project / "visuals" / f"plan-v5-{digest}-{identity}.json"
    if checkpoint.is_file():
        return json.loads(checkpoint.read_text("utf8"))
    plan = direct(timeline["scenes"], quiet=pauses(audio) if stamp else None)
    plan["timeline_sha256"] = digest
    save(checkpoint, plan)
    return plan


def build(root, job, plan=None):
    from agents.production.director import direct
    from agents.production.kinetic import Composition, GraphicSequence

    project = prepare_project(Path(root), job["task_id"])
    version = job["version"]
    timeline = json.loads((project / "audio" / f"v{version}" / "timeline.json").read_text("utf8"))
    if (timeline["task"], timeline["version"], timeline["script_version"]) != (
        job["task_id"],
        version,
        job["script_version"],
    ):
        raise ValueError("Wrong timeline")
    folder = project / "visuals"
    assets = folder / "assets"
    assets.mkdir(exist_ok=True)
    if assets.resolve().parent != folder.resolve():
        raise ValueError("Asset folder")
    manifest = assets / "licenses.json"
    entries = json.loads(manifest.read_text("utf-8-sig")) if manifest.is_file() else {}
    cache = folder / "cache"
    cache.mkdir(exist_ok=True)
    scenes = timeline["scenes"]
    if not 1 <= len(scenes) <= 300:
        raise ValueError("Scene count")
    if (
        plan
        and plan.get("timeline_sha256")
        != hashlib.sha256(json.dumps(timeline, sort_keys=True).encode()).hexdigest()
    ):
        raise ValueError("Timeline changed while planning")
    plan = plan or direct(scenes)
    total = sum(len(s["shots"]) for s in plan["scenes"])
    board = Image.new("RGB", (1440, 270 * math.ceil(min(12, total) / 3)), "#132236")
    counter = 0
    first_images = []
    sequence = GraphicSequence()
    rows = []
    with tempfile.TemporaryDirectory(dir=folder) as temp:
        tmp = Path(temp)
        for n, scene in enumerate(scenes):
            if scene["index"] != n or not 0 <= scene["start"] < scene["end"] <= timeline["seconds"]:
                raise ValueError("Scene timing")
            pic, credit = source_for(assets, entries.get(str(n)))
            shots = [dict(shot) for shot in plan["scenes"][n]["shots"]]
            if pic is None:
                from agents.production.motion_art import stage_shots

                prior = rows[-1]["shots"][-1] if rows else {}
                previous = prior.get("motif") if prior.get("asset", {}).get("strategy") == "graphic" else None
                stage_shots(shots, previous)
            for shot in shots:
                shot["engine"] = "kinetic-1"
                composition = Composition(shot, counter, total, pic, sequence=sequence, textless=True)
                if composition.motif:
                    shot["motif"] = composition.motif
                key = hashlib.sha256(
                    json.dumps(
                        [5, shot, credit, counter, total, composition.variant], sort_keys=True
                    ).encode()
                ).hexdigest()
                image = cache / (key + ".png")
                if not image.exists():
                    output = tmp / (key + ".png")
                    composition.frame(0.58).save(output, compress_level=2)
                    output.replace(image)
                if counter < 12:
                    with Image.open(image) as im:
                        board.paste(im.resize((480, 270)), (480 * (counter % 3), 270 * (counter // 3)))
                        if counter < 2:
                            first_images.append(composition)
                shot["file"] = "../cache/" + image.name
                counter += 1
            rows.append(
                dict(
                    index=n,
                    start=scene["start"],
                    end=scene["end"],
                    direction=scene.get("visual", ""),
                    file=shots[0]["file"],
                    shots=shots,
                    credit=credit,
                    motion=shots[0]["motion"],
                )
            )
        result = dict(
            task=job["task_id"], audio_version=version, script_version=job["script_version"], frames=rows
        )
        revision = hashlib.sha256(json.dumps(result, sort_keys=True).encode()).hexdigest()[:16]
        dest = folder / f"v{version}-{revision}"
        if not dest.exists():
            out = tmp / "result"
            out.mkdir()
            board.save(out / "preview.jpg", quality=90)
            (out / "storyboard.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), "utf8")
            from agents.production.kinetic import cut

            first, second = first_images[0], first_images[-1]
            frames = []
            for i in range(20):
                p = i / 19
                image = first.frame(p)
                if first is not second and p > 0.4:
                    image = cut(image, second.frame((p - 0.4) * 1.3), (p - 0.4) * 3, second, 1)
                frames.append(image.resize((640, 360)))
            frames[0].save(out / "motion.webp", save_all=True, append_images=frames[1:], duration=65, loop=0)
            record(out, job["task_id"], job["script_version"], version, "storyboard", dest.name)
            out.rename(dest)
    return dest
