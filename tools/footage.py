"""Search NASA or stage a local/official MP4 as an unapproved library excerpt."""

import argparse
import asyncio
import hashlib
import json
import math
import re
import subprocess
import tempfile
from pathlib import Path
from urllib.parse import urlencode

import aiohttp

from agents.production.editor import binary
from services.media.library import inspect
from services.media.vision import inspect_source
from services.research.http import fetch


async def search(term):
    if not 1 <= len(term.strip()) <= 150:
        raise ValueError("Search length")
    url = "https://images-api.nasa.gov/search?" + urlencode(dict(q=term, media_type="video", page_size=10))
    _, _, body = await fetch(url, redirects=0, limit=512000)
    for entry in json.loads(body)["collection"]["items"][:10]:
        info = entry["data"][0]
        key = info["nasa_id"]
        if re.fullmatch(r"[a-zA-Z0-9_-]{1,140}", key):
            print(
                json.dumps(
                    dict(
                        title=info["title"][:200],
                        review="https://images.nasa.gov/details/" + key,
                        candidate=f"https://images-assets.nasa.gov/video/{key}/{key}~orig.mp4",
                    )
                )
            )


def nasa_url(url):
    return bool(
        re.fullmatch(
            r"https://images-assets\.nasa\.gov/video/([A-Za-z0-9_-]{1,140})/\1~(?:orig|large|medium)\.mp4",
            url,
        )
    )


def encode(path, output, start, seconds):
    if not (0 <= start <= 7200 and 3 <= seconds <= 10 and math.isfinite(start)):
        raise ValueError("Invalid time")
    if path.suffix.lower() != ".mp4" or not path.is_file() or not 0 < path.stat().st_size <= 2_000_000_000:
        raise ValueError("Expected local MP4 up to 2 GB")
    opts = ["-v", "error", "-protocol_whitelist", "file", "-f", "mov"]
    stream = json.loads(
        subprocess.run(
            [
                binary("ffprobe"),
                *opts,
                "-select_streams",
                "v:0",
                "-show_entries",
                "stream=width,height,codec_name:format=duration",
                "-of",
                "json",
                str(path),
            ],
            capture_output=True,
            check=True,
            timeout=12,
        ).stdout
    )
    track = stream["streams"][0]
    if not (
        track["codec_name"] in {"h264", "hevc", "av1", "vp9"}
        and 1280 <= track["width"] <= 4096
        and 720 <= track["height"] <= 2160
        and start + seconds <= float(stream["format"]["duration"]) + 0.04
    ):
        raise ValueError("Expected HD video and valid excerpt")
    subprocess.run(
        [
            binary("ffmpeg"),
            "-nostdin",
            "-n",
            *opts,
            "-threads",
            "2",
            "-ss",
            str(start),
            "-i",
            str(path),
            "-t",
            str(seconds),
            "-map",
            "0:v:0",
            "-map_metadata",
            "-1",
            "-an",
            "-sn",
            "-dn",
            "-vf",
            "fps=30,scale=min(1920\\,iw):min(1080\\,ih):force_original_aspect_ratio=decrease:force_divisible_by=2",
            "-pix_fmt",
            "yuv420p",
            "-c:v",
            "libvpx-vp9",
            "-threads",
            "4",
            "-deadline",
            "realtime",
            "-cpu-used",
            "5",
            "-b:v",
            "3900k",
            "-fs",
            "8000000",
            str(output),
        ],
        capture_output=True,
        check=True,
        timeout=120,
    )
    item, body = inspect(dict(path=output, kind="video"))
    if item["seconds"] + 0.04 < seconds:
        raise ValueError("Truncated excerpt")
    return body, inspect_source(body, True, min(6, seconds))


def stage(args):
    remote = nasa_url(args.input)
    if not remote and ("://" in args.input or not args.source or not args.license):
        raise ValueError("Local MP4 requires source and license")
    source = args.input if remote else args.source
    license_name = "NASA-media" if remote else args.license
    if license_name in ("pexels", "pixabay"):
        from services.media.stock import valid_page

        if not valid_page(license_name, source):
            raise ValueError("Expected public video page")
    if license_name == "NASA-media" and not nasa_url(source):
        raise ValueError("Invalid NASA source")
    if license_name == "CC-BY-4.0" and not source.startswith("https://"):
        raise ValueError("Expected attribution URL")
    if not all(0 < len(s.strip()) <= 350 for s in (args.title, args.creator, source)):
        raise ValueError("Invalid credits")
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "input.mp4" if remote else Path(args.input).resolve()
        if remote:
            _, _, data = asyncio.run(fetch(source, nasa_video=True, redirects=0))
            path.write_bytes(data)
        body, detail = encode(path, Path(tmp) / "clip.webm", args.start, args.seconds)
    name = hashlib.sha256(body).hexdigest() + ".webm"
    row = dict(
        file=name,
        title=args.title,
        creator=args.creator,
        source=source,
        license=license_name,
        approved=False,
        excerpt_start=args.start,
        seconds=args.seconds,
        inspection=detail,
    )
    # Each import is a separate package. Never append to an active catalog.
    args.output.mkdir(parents=True, exist_ok=False)
    (args.output / name).write_bytes(body)
    (args.output / "library.json").write_text(json.dumps([row], ensure_ascii=False, indent=2), "utf8")
    print(args.output, json.dumps(detail), "pending")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("search").add_argument("query")
    command = commands.add_parser("stage")
    command.add_argument("input")
    command.add_argument("output", type=Path)
    command.add_argument("--title", required=True)
    command.add_argument("--creator", required=True)
    command.add_argument("--source")
    command.add_argument(
        "--license", choices=["owned", "CC0-1.0", "CC-BY-4.0", "NASA-media", "pexels", "pixabay"]
    )
    command.add_argument("--start", type=float, default=0)
    command.add_argument("--seconds", type=float, default=6)
    args = parser.parse_args()
    try:
        if args.command == "search":
            asyncio.run(search(args.query))
        else:
            stage(args)
    except (
        aiohttp.ClientError,
        OSError,
        ValueError,
        TypeError,
        KeyError,
        IndexError,
        subprocess.SubprocessError,
    ) as exc:
        raise SystemExit("Footage import failed: " + type(exc).__name__) from None
