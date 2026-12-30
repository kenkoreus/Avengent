"""Batch rendering inside one isolated VieNeu process."""

import ctypes
import json
import os
import sys
import time
import wave
from ctypes import wintypes
from pathlib import Path


def memory():
    class Counters(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("faults", wintypes.DWORD)] + [
            (name, ctypes.c_size_t) for name in "peak rss a b c d e f".split()
        ]

    info = Counters()
    if not ctypes.windll.psapi.GetProcessMemoryInfo(
        wintypes.HANDLE(-1), ctypes.byref(info), ctypes.sizeof(info)
    ):
        raise ctypes.WinError()
    return dict(rss_mb=round(info.rss / 1048576, 1), peak_mb=round(info.peak / 1048576, 1))


def render(items, folder, checkpoint=None):
    start = time.perf_counter()
    from vieneu import Vieneu

    model = Vieneu()
    report = dict(
        load_s=round(time.perf_counter() - start, 3), cores=os.cpu_count(), initial=memory(), clips=[]
    )
    for n, item in enumerate(items, 1):
        start = time.perf_counter()
        cpu = time.process_time()
        path = folder / f"{n:03}.wav"
        audio = model.infer(item["text"], voice=item["voice"])
        model.save(audio, str(path))
        elapsed = time.perf_counter() - start
        used = time.process_time() - cpu
        with wave.open(str(path), "rb") as f:
            duration = f.getnframes() / f.getframerate()
            if not duration or f.getframerate() != 48000:
                raise ValueError("Invalid audio")
        if checkpoint is not None:
            # Same filesystem. Link only a finished WAV, never replace a prior checkpoint.
            index = int(item["index"])
            try:
                os.link(path, checkpoint / f"{index:03}.wav")
            except FileExistsError:
                pass
        row = dict(
            index=n,
            voice=item["voice"],
            seconds=round(duration, 3),
            render_s=round(elapsed, 3),
            cpu_s=round(used, 3),
            **memory(),
        )
        report["clips"].append(row)
        (folder / "metrics.json").write_text(json.dumps(report, indent=2), encoding="utf8")
    return report


if __name__ == "__main__":
    render(
        json.loads(sys.stdin.buffer.read()),
        Path(sys.argv[1]),
        Path(sys.argv[2]) if len(sys.argv) > 2 else None,
    )
