"""Build shot timings from the approved recording, never estimated text length."""
import json
from uuid import uuid4

from agents.production.voice import voice
from core.exceptions import InvalidAction


def save(path, value):
    tmp = path.with_suffix(f".{uuid4().hex}.tmp")
    try:
        tmp.write_text(json.dumps(value, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def storyboard(store, projects, actor, key):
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
        shots = [dict(start=edges[i], end=edges[i+1], visual=idea) for i, idea in enumerate(ideas)]
        asset = folder / f"scene-{number}.json"
        chosen = json.loads(asset.read_text(encoding="utf-8")) if asset.exists() else None
        rows.append(dict(**item, shots=shots, asset=chosen))
    board = dict(task=task["task_id"], version=task["script_version"], revision=audio.name, scenes=rows)
    save(folder / "storyboard.json", board)
    return folder, board
