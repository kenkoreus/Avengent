"""Private project volumes and immutable metadata for a single trusted host."""

import os
import re
from pathlib import Path
from typing import Protocol

from dotenv import dotenv_values

from core.config import ENV_FILE, ROOT


def project_root(env=None):
    if env is None:
        env = {**dotenv_values(ENV_FILE), **os.environ}
    value = (env.get("PROJECTS_PATH") or "").strip()
    if not value:
        return ROOT / "data/projects"
    path = Path(value)
    if not path.is_absolute() or not path.is_dir() or path.is_symlink() or path.is_junction():
        raise ValueError("PROJECTS_PATH")
    resolved = path.resolve()
    if ROOT.is_relative_to(resolved) or resolved == resolved.parent:
        raise ValueError("PROJECTS_PATH")
    return resolved


class MetadataStore(Protocol):
    def create(self, name: str, payload: bytes) -> None: ...


class DirectoryMetadata:
    """Write a single private filename within an unpublished revision directory."""

    def __init__(self, folder: Path):
        self.folder = folder

    def create(self, name: str, payload: bytes) -> None:
        if not re.fullmatch(r"[a-z][a-z0-9_-]*[.]json", name) or Path(name).is_reserved():
            raise ValueError("Invalid metadata name")
        if self.folder.is_symlink() or self.folder.is_junction():
            raise ValueError("Linked revision directory")
        with (self.folder / name).open("xb") as stream:
            stream.write(payload)
