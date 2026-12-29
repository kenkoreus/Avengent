from pathlib import Path


def checkpoint_path(store):
    path = Path(store.path).resolve()
    from core.config import ROOT

    legacy = path.with_name(path.name + ".checkpoints.sqlite3")
    if path == ROOT / "data" / "avengent.sqlite3" and not legacy.exists():
        return path.with_name("checkpoints.sqlite3")
    return legacy
