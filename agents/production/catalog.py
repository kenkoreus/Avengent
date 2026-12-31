"""Index immutable script revisions and selected output files of one YouTube task."""

import json
import re
from io import BytesIO

from agents.production.artifacts import AGENT_ID
from core.artifacts import manifest
from infrastructure.artifact_catalog import entry

FILES = {
    "video": "video.mp4",
    "subtitle": "voice.srt",
    "thumbnail": "thumbnail.jpg",
    "quality": "quality.json",
    "critic": "critic.json",
    "repair": "repair.json",
    "voice": "narration.wav",
    "storyboard": "preview.jpg",
    "script": "script.txt",
}
LAYOUTS = {
    "audio": (r"v[1-9][0-9]*",),
    "visuals": (r"v[1-9][0-9]*-[a-f0-9]{16}",),
    "renders": (r"v[1-9][0-9]*", r"voice-[1-9][0-9]*|[a-f0-9]{12}", r"[a-f0-9]{12}"),
}


def safe(path):
    return not path.is_symlink() and not path.is_junction()


def folders(root, patterns):
    if not safe(root) or not root.is_dir():
        return
    if not patterns:
        yield root
        return
    for child in root.iterdir():
        if re.fullmatch(patterns[0], child.name):
            yield from folders(child, patterns[1:])


def media_file(project, location, kind):
    parts = location.split("/")
    patterns = LAYOUTS.get(parts[0])
    if not patterns or len(parts) != len(patterns) + 2 or parts[-1] != FILES[kind]:
        raise FileNotFoundError
    if not all(re.fullmatch(pattern, value) for pattern, value in zip(patterns, parts[1:-1], strict=True)):
        raise FileNotFoundError
    path = project
    for part in parts:
        path = path / part
        if not safe(path):
            raise FileNotFoundError
    if not safe(project) or not path.is_file() or path.stat().st_nlink != 1:
        raise FileNotFoundError
    return path.open("rb")


class YouTubeOutputs:
    def __init__(self, store, projects):
        self.store, self.projects = store, projects

    def open(self, row):
        if row["agent_id"] != AGENT_ID or not re.fullmatch(r"AVG-[A-F0-9]{8}", row["task_id"]):
            raise FileNotFoundError
        if row["kind"] == "script":
            with self.store.connection() as db:
                script = db.execute(
                    "SELECT script FROM script_versions WHERE task_id=? AND version=?",
                    (row["task_id"], row["version"]),
                ).fetchone()
            if not script:
                raise FileNotFoundError
            return BytesIO(script[0].encode())
        return media_file(self.projects / row["task_id"], row["location"], row["kind"])

    def scan(self, task):
        if not re.fullmatch(r"AVG-[A-F0-9]{8}", task) or not self.store.get(task):
            raise FileNotFoundError
        with self.store.connection() as db:
            scripts = dict(
                db.execute(
                    "SELECT version,script FROM script_versions WHERE task_id=? ORDER BY version", (task,)
                )
            )
        results = []
        for version, text in scripts.items():
            meta = manifest(
                agent_id=AGENT_ID,
                task_id=task,
                kind="script",
                version=str(version),
                run_key=f"script-{version}",
            )
            results.append(entry(meta, "", BytesIO(text.encode())))
        project = self.projects / task
        if not safe(project):
            raise FileNotFoundError
        for area, patterns in LAYOUTS.items():
            for folder in folders(project / area, patterns):
                marker = folder / "artifact.json"
                if not safe(marker) or not marker.is_file() or marker.stat().st_size > 4096:
                    continue
                try:
                    data = json.loads(marker.read_bytes())
                    script, audio = data["script_version"], data["audio_version"]
                    if type(script) is not int or script not in scripts:
                        continue
                    kind = {"audio": "voice", "visuals": "storyboard", "renders": "video"}[area]
                    if area == "audio" and folder.name != f"v{audio}":
                        continue
                    if area == "visuals" and not folder.name.startswith(f"v{audio}-"):
                        continue
                    if area == "renders" and (
                        folder.parent.parent.name != f"v{script}"
                        or folder.parent.name not in (f"voice-{audio}", str(audio))
                    ):
                        continue
                    version = str(audio) if area == "audio" else folder.name
                    run = f"script-{script}/voice-{audio}"
                    meta = manifest(agent_id=AGENT_ID, task_id=task, kind=kind, version=version, run_key=run)
                    if not meta.items() <= data.items():
                        continue
                except (ValueError, KeyError, TypeError, RecursionError):
                    continue
                kinds = (
                    ("video", "subtitle", "thumbnail", "quality", "critic", "repair")
                    if area == "renders"
                    else (kind,)
                )
                for output in kinds:
                    location = (folder / FILES[output]).relative_to(project).as_posix()
                    try:
                        with media_file(project, location, output) as stream:
                            item = manifest(
                                agent_id=AGENT_ID, task_id=task, kind=output, version=version, run_key=run
                            )
                            results.append(entry(item, location, stream))
                    except FileNotFoundError:
                        continue
        return results
