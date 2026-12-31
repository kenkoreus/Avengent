"""Windows and Linux launchers. Keep bootstrap imports in the standard library."""

import argparse
import hashlib
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import zipfile
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from urllib.request import Request, urlopen

from core.runtime import interpreter, lock_process

ROOT = Path(__file__).resolve().parents[1]
ENVS = {name: interpreter(ROOT, name) for name in (".venv", ".venv-tts", ".venv-vision", ".venv-align")}
MAIN = ENVS[".venv"]
ALIGN = ENVS[".venv-align"]
FF_BUILD = "ffmpeg-9.1-essentials_build"
FF_HASH = "b9bbbb3acece000cbeec994f856649354e52c773807841e78908374b24d658fd"


def run(*args, **kwargs):
    return subprocess.run(args, cwd=ROOT, check=True, **kwargs)


def verify_python(exe):
    run(
        exe,
        "-B",
        "-c",
        "import sys; sys.exit(0 if sys.version_info[:2]==(3,12) and sys.maxsize>2**32 else 1)",
    )


def install_ffmpeg():
    from agents.production.editor import binary
    from core.exceptions import InvalidAction

    try:
        for name in ("ffmpeg", "ffprobe"):
            binary(name)
        return
    except InvalidAction:
        pass
    if os.name != "nt":
        raise SystemExit("Install ffmpeg and ffprobe on PATH before setup.")
    root = ROOT / "data/bin"
    root.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        archive = Path(tmp) / "ffmpeg.zip"
        print("Downloading FFmpeg essentials from Gyan...", flush=True)
        with urlopen(f"https://www.gyan.dev/ffmpeg/builds/packages/{FF_BUILD}.zip", timeout=120) as src:
            with archive.open("wb") as dst:
                shutil.copyfileobj(src, dst)
        with archive.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != FF_HASH:
                raise SystemExit("FFmpeg checksum mismatch. Install manually per docs/SETUP_WINDOWS.md.")
        with zipfile.ZipFile(archive) as bundle:
            for exe in ("ffmpeg.exe", "ffprobe.exe"):
                target = root / FF_BUILD / "bin" / exe
                target.parent.mkdir(parents=True, exist_ok=True)
                if not target.exists():
                    staged = Path(tmp) / exe
                    with bundle.open(f"{FF_BUILD}/bin/{exe}") as src, staged.open("wb") as dst:
                        shutil.copyfileobj(src, dst)
                    staged.rename(target)


def setup(args):
    if sys.version_info[:2] != (3, 12) or sys.maxsize <= 2**32:
        raise SystemExit("Python 3.12 x64 required. Back up incompatible environments before recreating.")
    for name, exe in ENVS.items():
        print(f"Preparing {name}", flush=True)
        if not exe.is_file():
            run(sys.executable, "-m", "venv", ROOT / name)
        verify_python(exe)
        req = "requirements-dev.txt" if exe == MAIN else "requirements" + name[5:] + ".txt"
        pip = [exe, "-m", "pip", "--disable-pip-version-check"]
        if exe == ALIGN:
            run(*pip, "install", "--index-url", "https://download.pytorch.org/whl/cpu", "torch==2.8.0+cpu")
        run(*pip, "install", "-r", req)
        run(*pip, "check")
    # The first installation may be running under the system Python launcher.
    if Path(sys.executable) != MAIN:
        return run(MAIN, "-B", "-m", "tools.operations", "assets", *sys.argv[2:]).returncode
    return assets(args)


def assets(args):
    env = ROOT / ".env"
    if not env.exists():
        with env.open("xb") as target:
            target.write((ROOT / ".env.example").read_bytes())
        print("Created .env. Configure Discord before starting.")
    if not args.skip_ffmpeg:
        install_ffmpeg()
        ffmpeg_check()
    if not args.skip_models:
        for module in ("setup_vision", "setup_multilingual", "setup_aesthetic", "setup_story"):
            run(MAIN, "-B", "-m", "tools." + module)
        run(
            ALIGN,
            "-B",
            "-c",
            "import whisper; whisper._download(whisper._MODELS['base'],'data/models/align',False)",
        )
        voice_check(offline=False)
    print("Setup complete. Run python -m tools.operations doctor using the main environment.")
    return 0


def voice_check(offline=True):
    env = dict(os.environ)
    if offline:
        env.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1")
    # Use a temporary sample, preserving the user's demo and task files.
    run(
        MAIN,
        "-B",
        "-c",
        "import tempfile; from pathlib import Path; "
        "from services.tts.engine import generate_audio; "
        "tmp=tempfile.TemporaryDirectory(); generate_audio('Xin chào',Path(tmp.name)/'test.wav'); tmp.cleanup()",
        env=env,
        timeout=900 if not offline else 120,
        capture_output=True,
    )


def ffmpeg_check():
    from agents.production.editor import binary

    for name in ("ffmpeg", "ffprobe"):
        run(binary(name), "-version", capture_output=True, timeout=15)
    for flag, required in [("-encoders", ("libx264", "aac")), ("-filters", ("subtitles",))]:
        output = run(binary("ffmpeg"), "-hide_banner", flag, capture_output=True, timeout=15).stdout
        if any(item.encode() not in output.split() for item in required):
            raise RuntimeError("FFmpeg lacks required codecs or filters")


def database_check(path):
    if not path.exists():
        print(f"[INFO] {path.name}: new database, initialized on first use")
        return
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=3)) as db:
        if db.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
            raise RuntimeError("SQLite quick_check failed")


def configuration():
    from main import configured_bot

    return configured_bot()


def discord_check(bot, token):
    import json

    request = Request(
        f"https://discord.com/api/v10/guilds/{bot.guild.id}",
        headers={"Authorization": "Bot " + token, "User-Agent": "DiscordBot (https://discord.com, 1.0)"},
    )
    with urlopen(request, timeout=15) as response:
        if int(json.load(response)["id"]) != bot.guild.id:
            raise RuntimeError("Guild mismatch")


def check_whisper():
    run(
        ALIGN,
        "-B",
        "-c",
        "import hashlib,whisper,torch,sys; "
        "f=open('data/models/align/base.pt','rb'); "
        "sys.exit(0 if torch.version.cuda is None and hashlib.file_digest(f,'sha256').hexdigest()"
        "==whisper._MODELS['base'].split('/')[-2] else 1)",
        capture_output=True,
        timeout=90,
    )


def doctor(args):
    failures, warnings = [], []

    def check(label, func, optional=False):
        try:
            if func() is False:
                raise RuntimeError
            print("[OK]", label, flush=True)
            return True
        except Exception as exc:
            (warnings if optional else failures).append(label)
            print("[WARN]" if optional else "[FAIL]", label, type(exc).__name__, flush=True)
            return False

    def environment(exe):
        verify_python(exe)
        run(exe, "-m", "pip", "check", timeout=120)

    for name, exe in ENVS.items():
        check(name + " Python 3.12 x64 + pip check", lambda: environment(exe), exe != MAIN)
    from core.runtime import font_file

    def fonts():
        from PIL import ImageFont

        for ui in (True, False):
            for bold in (True, False):
                ImageFont.truetype(font_file(ui=ui, bold=bold), 24)

    check("Video fonts", fonts)
    check("FFmpeg + FFprobe + libx264 + AAC + subtitles", ffmpeg_check)
    check("VieNeu offline synthesis", voice_check, True)
    check("Whisper Base CPU checksum", check_whisper, True)

    def vision_check():
        from services.media import vision

        for label, func in [
            ("CLIP", vision.available),
            ("Multilingual", vision.multilingual),
            ("LAION", vision.aesthetic_available),
        ]:
            check(label, func, True)

    check("Vision module", vision_check)

    def configured():
        from dotenv import dotenv_values

        from core.checkpoints import checkpoint_path
        from tools.youtube_login import CLIENT, READ_TOKEN, TOKEN

        missing = dotenv_values(ROOT / ".env.example").keys() - dotenv_values(ROOT / ".env").keys()
        if missing:
            print("[INFO] Missing .env keys (may be optional):", ", ".join(sorted(missing)))
        bot, token, path = configuration()
        print("[INFO] Engine:", bot.store.engine, "| AI:", "on" if bot.settings else "off")
        check("SQLite", lambda: database_check(path))
        check("Checkpoint", lambda: database_check(checkpoint_path(SimpleNamespace(path=path))))
        check(
            "YouTube credentials present", lambda: all(p.is_file() for p in (CLIENT, TOKEN, READ_TOKEN)), True
        )
        if args.online:
            check("Discord guild access", lambda: discord_check(bot, token))
            if bot.settings:
                check(
                    "Gemini billing",
                    lambda: run(MAIN, "-B", "-m", "tools.check_gemini", "--check-only", timeout=90),
                )
            check(
                "YouTube + Analytics", lambda: run(MAIN, "-B", "-m", "tools.check_youtube", timeout=120), True
            )

    check("Bot configuration", configured)
    if args.tests:
        check("Offline tests", lambda: run(MAIN, "-B", "-m", "unittest", "discover"))
    print(f"{len(failures)} failure(s), {len(warnings)} warning(s)")
    return int(bool(failures or (args.strict and warnings)))


def start(args):
    if args.check_only:
        _, _, path = configuration()
        database_check(path)
        print("Bot configuration OK. No Discord connection or workers started.")
        return 0

    from main import main as launch

    with (ROOT / "data/start.lock").open("a+b") as lock:
        lock.seek(0)
        try:
            lock_process(lock)
        except OSError:
            raise SystemExit("Unable to acquire the local AVENGENT process lock.") from None
        launch()
    return 0


def main():
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(required=True)
    for name in ("setup", "assets"):
        sub = commands.add_parser(name)
        sub.add_argument("--skip-models", action="store_true")
        sub.add_argument("--skip-ffmpeg", action="store_true")
        sub.set_defaults(handler=setup if name == "setup" else assets)
    sub = commands.add_parser("doctor")
    for flag in ("online", "tests", "strict"):
        sub.add_argument("--" + flag, action="store_true")
    sub.set_defaults(handler=doctor)
    sub = commands.add_parser("start")
    sub.add_argument("--check-only", action="store_true")
    sub.set_defaults(handler=start)
    args = parser.parse_args()
    try:
        return args.handler(args)
    except Exception as exc:
        print(
            "Operation failed:",
            type(exc).__name__,
            "Check .env and run tools.operations doctor.",
            file=sys.stderr,
        )
        return 1


if __name__ == "__main__":
    sys.exit(main())
