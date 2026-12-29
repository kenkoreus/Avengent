"""Local directories for assets belonging to a Discord task."""

import re

ASSET_DIRS = ("research", "scripts", "audio", "visuals", "subtitles", "renders", "thumbnails")


def prepare_project(projects, task_id):
    if not re.fullmatch(r"AVG-[0-9A-F]{8}", task_id):
        raise ValueError("Invalid task ID")
    project = projects / task_id
    for name in ASSET_DIRS:
        (project / name).mkdir(parents=True, exist_ok=True)
    return project
