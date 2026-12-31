"""Offline host check with disposable SQLite, a private project volume and synthetic media."""

import json
import platform
import subprocess
import tempfile
import time
from pathlib import Path

from agents.production.editor import binary
from agents.production.quality import audit_detail, audit_motion
from core.runtime import production_lock
from infrastructure.repositories import Store
from infrastructure.storage import project_root
from services.media.captions import Segment, caption_transcript
from tools.operations import ffmpeg_check
from tools.snapshot import transfer


def exercise(root):
    projects = root / "volume"
    projects.mkdir()
    projects = project_root({"PROJECTS_PATH": str(projects)})
    db = root / "test.sqlite3"
    with production_lock(db):
        Store(db).setup()
        srt, _ = caption_transcript([Segment(0, 2, "Thử nghiệm phụ đề tiếng Việt")])
        (projects / "sample.srt").write_text(srt, encoding="utf8")
        ffmpeg_check()
        ffmpeg = binary("ffmpeg")
        started = time.monotonic()
        subprocess.run(
            [
                ffmpeg,
                "-nostdin",
                "-v",
                "error",
                "-f",
                "lavfi",
                "-i",
                "testsrc2=size=640x360:rate=30:duration=2",
                "-f",
                "lavfi",
                "-i",
                "sine=frequency=440:duration=2",
                "-vf",
                "subtitles=sample.srt",
                "-c:v",
                "libx264",
                "-threads",
                "2",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                "video.mp4",
            ],
            cwd=projects,
            timeout=90,
            check=True,
        )
        elapsed = round(time.monotonic() - started, 3)
        info = subprocess.check_output(
            [
                binary("ffprobe"),
                "-v",
                "error",
                "-show_entries",
                "stream=codec_name",
                "-of",
                "json",
                "video.mp4",
            ],
            cwd=projects,
            timeout=30,
        )
        codecs = sorted(s["codec_name"] for s in json.loads(info)["streams"])
        motion = audit_motion(projects, ffmpeg, 30)
        detail = audit_detail(projects, ffmpeg)
        if codecs != ["aac", "h264"] or motion["frames"] != 60 or motion["max_luma_delta"] <= 0:
            raise RuntimeError("Unexpected media output")
        backup = root / "backup"
        transfer(backup, database=db, projects=projects)
    restored = root / "restored"
    transfer(restored, snapshot=backup)
    with production_lock(restored / "avengent.sqlite3"):
        Store(restored / "avengent.sqlite3").setup()
    return dict(
        system=platform.system(),
        machine=platform.machine(),
        python=platform.python_version(),
        codecs=codecs,
        render_seconds=elapsed,
        video_bytes=(restored / "projects/video.mp4").stat().st_size,
        motion=motion,
        detail=detail,
        restore="verified",
    )


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        print(json.dumps(exercise(Path(tmp).resolve())))
