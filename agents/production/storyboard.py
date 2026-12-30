"""Build shot timings from the approved recording, never estimated text length."""

import json
from uuid import uuid4

from agents.production.recording import voice
from core.exceptions import InvalidAction


def save(path, value):
    tmp = path.with_suffix(f".{uuid4().hex}.tmp")
    try:
        tmp.write_text(json.dumps(value, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def storyboard(store, projects, actor, key):
    task = store.get(key)
    if not task or task["status"] != "SCRIPT_APPROVED":
        raise InvalidAction("Cần duyệt kịch bản trước.")
    job = store.voice_status(task["task_id"])
    if job:
        return queued_board(store, projects, task, job)
    audio, approved = voice(store, projects, actor, key, "preview")
    if not approved:
        raise InvalidAction("Duyệt bản thu hiện tại bằng /voice trước.")
    folder = audio.parents[2] / "visuals" / audio.parent.name / audio.name
    folder.mkdir(parents=True, exist_ok=True)
    timing = json.loads((audio / "timeline.json").read_text(encoding="utf-8"))
    task = store.get(key)
    try:
        brief = json.loads(task["script"])
    except ValueError:
        brief = {}
    scenes = brief.get("scenes") if isinstance(brief, dict) else None
    scenes = scenes or [{"visual": task["topic"]}]
    if len(scenes) != len(timing):
        raise InvalidAction("Số cảnh không khớp với bản thu.")
    rows = []
    for item, scene in zip(timing, scenes):
        number = item["scene"]
        ideas = [s.strip() for s in scene.get("visual", "").split("|") if s.strip()] or [task["topic"]]
        start, end = item["start"], item["end"]
        edges = [start + (end - start) * i / len(ideas) for i in range(len(ideas))] + [end]
        shots = [dict(start=edges[i], end=edges[i + 1], visual=idea) for i, idea in enumerate(ideas)]
        asset = folder / f"scene-{number}.json"
        chosen = json.loads(asset.read_text(encoding="utf-8")) if asset.exists() else None
        rows.append(dict(**item, shots=shots, asset=chosen))
    board = dict(task=task["task_id"], version=task["script_version"], revision=audio.name, scenes=rows)
    save(folder / "storyboard.json", board)
    return folder, board


def slot_name(scene, shot, revision):
    if shot == 1:
        return str(scene)
    return f"{scene}-{revision}-shot-{shot}"


def media_slots(board):
    for row in board["scenes"]:
        shots = row["shots"] if row.get("local", {}).get("shots") else row["shots"][:1]
        for i, shot in enumerate(shots, 1):
            key = slot_name(row["scene"], i, board.get("visual_revision"))
            yield dict(
                key=key,
                pinned=((row.get("local") or {}).get("credit") or {}).get("license", "generated")
                != "generated",
                scene=row["scene"],
                number=i,
                shot=shot,
                narration=(shot.get("excerpt") or row.get("text") or "").strip(),
                asset=row["asset"] if i == 1 else shot.get("selected"),
            )


def queued_board(store, projects, task, job):
    from infrastructure.projects import prepare_project

    key = task["task_id"]
    version = job["version"]
    script = task["script_version"]
    if job["state"] != "VOICE_APPROVED" or job["script_version"] != script:
        raise InvalidAction("Cần duyệt đúng bản thu hiện tại.")
    visual = store.visual_status(key)
    if not visual or visual["version"] != version or visual["state"] != "VISUAL_READY":
        raise InvalidAction("Chờ hình hoàn tất. Xem /status.")
    project = prepare_project(projects, key)
    audio = project / "audio" / f"v{version}"
    timeline = json.loads((audio / "timeline.json").read_text("utf8"))
    root = project / "visuals"
    frames = json.loads((root / visual["revision"] / "storyboard.json").read_text("utf8"))
    for data, field in [(timeline, "version"), (frames, "audio_version")]:
        if (data["task"], data[field], data["script_version"]) != (key, version, script):
            raise InvalidAction("Sai phiên bản tài nguyên.")
    folder = root / f"v{script}" / f"voice-{version}"
    folder.mkdir(parents=True, exist_ok=True)
    rows = []
    if not timeline["scenes"] or len(timeline["scenes"]) != len(frames["frames"]):
        raise InvalidAction("Số cảnh không khớp.")
    for n, (item, image) in enumerate(zip(timeline["scenes"], frames["frames"], strict=True), 1):
        if item["index"] != n - 1 or any(item[k] != image[k] for k in ("index", "start", "end")):
            raise InvalidAction("Sai thời gian cảnh.")
        path = folder / f"scene-{n}.json"
        asset = json.loads(path.read_text("utf8")) if path.exists() else None
        for pos, entry in enumerate(image.get("shots", []), 1):
            if pos == 1:
                continue
            selection = folder / ("scene-" + slot_name(n, pos, visual["revision"]) + ".json")
            if selection.is_file():
                entry["selected"] = json.loads(selection.read_text("utf8"))
        shot = dict(start=item["start"], end=item["end"], visual=item["visual"] or task["topic"])
        rows.append(
            dict(
                scene=n,
                start=item["start"],
                end=item["end"],
                text=item["text"],
                shots=image.get("shots") or [shot],
                asset=asset,
                local=image,
            )
        )
    board = dict(
        task=key,
        version=script,
        revision=folder.name,
        scenes=rows,
        audio_version=version,
        visual_revision=visual["revision"],
    )
    save(folder / "storyboard.json", board)
    return folder, board
