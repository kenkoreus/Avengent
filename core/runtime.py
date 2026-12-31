"""Host paths used by bootstrap and isolated media runtimes. Standard library only."""

import os
from contextlib import contextmanager
from pathlib import Path


def interpreter(root: Path, environment: str, *, platform=None) -> Path:
    platform = os.name if platform is None else platform
    return root / environment / ("Scripts/python.exe" if platform == "nt" else "bin/python")


def font_file(*, bold=False, ui=False):
    if os.name == "nt":
        family = ("segoeuib" if bold else "segoeui") if ui else ("arialbd" if bold else "arial")
        path = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts" / (family + ".ttf")
        if path.is_file():
            return str(path)
    return "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"


def lock_process(handle):
    """Exclusive until the handle closes. Only coordinates processes on the same host."""
    if os.name == "nt":
        import msvcrt

        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
    else:
        import fcntl

        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)


@contextmanager
def production_lock(database):
    """Share the same producer lock across the embedded and external launchers."""
    path = Path(database).resolve()
    with path.with_name(path.name + ".worker.lock").open("a+b") as handle:
        lock_process(handle)
        yield
