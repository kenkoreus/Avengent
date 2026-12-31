"""Stable identities for private, versioned results. No credentials or host paths."""

import json
from uuid import NAMESPACE_URL, uuid5


def identity(*parts):
    return str(uuid5(NAMESPACE_URL, json.dumps(["avengent", *parts], ensure_ascii=False)))


def manifest(*, agent_id, task_id, run_key, kind, version):
    if not all(isinstance(v, str) and v.strip() for v in (agent_id, task_id, run_key, kind, version)):
        raise ValueError("Incomplete artifact identity")
    return {
        "schema_version": 1,
        "agent_id": agent_id,
        "task_id": task_id,
        "run_id": identity("run", agent_id, task_id, run_key),
        "artifact_id": identity("artifact", agent_id, task_id, kind),
        "kind": kind,
        "version": version,
        "visibility": "private",
    }
