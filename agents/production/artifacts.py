"""A production run covers one script and voice revision, including all render trials."""

import json

from core.artifacts import manifest
from infrastructure.storage import DirectoryMetadata, MetadataStore

AGENT_ID = "youtube-channel"


def record(folder, task, script, audio, kind, revision, *, storage: MetadataStore | None = None):
    run = f"script-{script}/voice-{audio}"
    data = manifest(agent_id=AGENT_ID, task_id=task, run_key=run, kind=kind, version=str(revision))
    data.update(script_version=script, audio_version=audio)
    # Only write inside a new, unpublished revision, never into an existing one.
    target = DirectoryMetadata(folder) if storage is None else storage
    target.create("artifact.json", json.dumps(data, indent=2).encode("utf8"))
