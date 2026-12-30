"""Opt-in HD stock discovery. Store only public metadata and silent, pending excerpts."""

import asyncio
import hashlib
import json
import os
import re
import subprocess
import tempfile
import time
from pathlib import Path
from urllib.parse import unquote, urlsplit

import aiohttp

from agents.production.storyboard import save
from core.exceptions import InvalidAction
from services.research.http import Pinned, checked
from tools.footage import encode

ROOT = Path(__file__).resolve().parents[2]
CACHE = ROOT / "data" / "stock-cache"
API = {"pexels": "https://api.pexels.com/v1/videos/search", "pixabay": "https://pixabay.com/api/videos/"}
HOSTS = {
    "pexels": {"videos.pexels.com", "static.videos.pexels.com", "static-videos.pexels.com"},
    "pixabay": {"cdn.pixabay.com"},
}
LOCK = asyncio.Lock()


def valid_page(provider, url):
    return bool(
        re.fullmatch(
            {
                "pexels": r"https://www\.pexels\.com/video/[\w-]+/?",
                "pixabay": r"https://pixabay\.com/videos/[\w-]+/?",
            }[provider],
            url,
        )
    )


def valid_clip(provider, url):
    if not isinstance(url, str) or not url or len(url) > 1024:
        return False
    u = checked(url)
    return (
        u.scheme == "https"
        and u.raw_host in HOSTS[provider]
        and not u.query_string
        and not u.fragment
        and url == str(u)
        and u.path.lower().endswith(".mp4")
    )


def parse(provider, data):
    result = []
    for item in data.get("videos" if provider == "pexels" else "hits", [])[:8]:
        try:
            pexels = provider == "pexels"
            page = item["url" if pexels else "pageURL"]
            author = item["user"]["name"] if pexels else item["user"]
            seconds = float(item["duration"])
            if (
                not 6 <= seconds <= 600
                or not valid_page(provider, page)
                or not isinstance(author, str)
                or not author.strip()
            ):
                continue
            variants = item["video_files"] if pexels else item["videos"].values()
            choices = []
            for v in variants:
                link = v.get("link" if pexels else "url")
                if not valid_clip(provider, link) or v.get("file_type", "video/mp4") != "video/mp4":
                    continue
                w, h = int(v["width"]), int(v["height"])
                if 1280 <= w <= 3840 and 720 <= h <= 2160 and w > h and int(v.get("size") or 0) <= 64_000_000:
                    choices.append((abs(h - 1080), link))
            if choices:
                description = (
                    unquote(urlsplit(page).path.strip("/").split("/")[-1]).replace("-", " ")
                    if pexels
                    else item.get("tags", "")
                )
                result.append(
                    dict(
                        source=page,
                        creator=" ".join(author.split())[:150],
                        url=min(choices)[1],
                        duration=seconds,
                        description=" ".join(str(description).split())[:350],
                    )
                )
        except (ValueError, TypeError, KeyError, AttributeError):
            continue
    return result


async def request(provider, *, term=None, key=None, clip=None):
    """No redirects, cookies, proxies or credential-bearing response logs."""
    search = term is not None
    headers = {"Accept-Encoding": "identity"}
    params = {}
    if search:
        if not key or not re.fullmatch(r"[a-zA-Z0-9_-]{8,256}", key):
            raise ValueError("Missing or invalid key")
        url = API[provider]
        params = dict(per_page=8)
        if provider == "pexels":
            params.update(query=term, orientation="landscape")
            headers["Authorization"] = key
        else:
            params.update(q=term, key=key, safesearch="true", video_type="film")
    else:
        if not valid_clip(provider, clip):
            raise ValueError("Invalid media host")
        url = clip
    limit = 512_000 if search else 64_000_000
    async with (
        asyncio.timeout(12 if search else 60),
        aiohttp.ClientSession(
            connector=aiohttp.TCPConnector(resolver=Pinned(), force_close=True),
            auto_decompress=False,
            cookie_jar=aiohttp.DummyCookieJar(),
        ) as session,
    ):
        async with session.get(url, params=params, headers=headers, allow_redirects=False) as response:
            if (
                response.status != 200
                or response.content_type != ("application/json" if search else "video/mp4")
                or response.headers.get("Content-Encoding", "identity") != "identity"
                or (response.content_length or 0) > limit
            ):
                raise ValueError("Stock response rejected")
            body = bytearray()
            async for chunk in response.content.iter_chunked(65536):
                body.extend(chunk)
                if len(body) > limit:
                    raise ValueError("Stock size limit")
            return json.loads(body) if search else bytes(body)


def digest(provider, term):
    return hashlib.sha256((provider + "\n" + term.casefold()).encode()).hexdigest()


def prepare(body, candidate, folder, provider, term):
    if len(body) > 64_000_000 or body[4:8] != b"ftyp":
        raise ValueError("Invalid MP4")
    start = round(max(0, (candidate["duration"] - 6) / 2), 3)
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "input.mp4"
        path.write_bytes(body)
        clip, detail = encode(path, Path(tmp) / "out.webm", start, 6)
    if detail.get("state") != "ok" or not detail.get("motion"):
        return False
    name = hashlib.sha256(clip).hexdigest() + ".webm"
    row = dict(
        file=name,
        title=candidate["description"] or provider + " video",
        requested_query=term,
        description=candidate["description"],
        source=candidate["source"],
        creator=candidate["creator"],
        license=provider,
        approved=False,
        inspection=detail,
        excerpt_start=start,
    )
    folder.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder.parent) as tmp:
        pack = Path(tmp) / "pack"
        pack.mkdir()
        (pack / name).write_bytes(clip)
        save(pack / "library.json", [row])
        pack.rename(folder)
    return True


async def stage(assets, provider, term):
    term = " ".join(term.split())
    if provider not in API or not 2 <= len(term) <= 100 or not re.fullmatch(r"[\w ,'-]+", term):
        return "invalid"
    token = digest(provider, term)
    root = assets / "stock"
    folder = root / token
    if (
        assets.resolve().parent != assets.parent.resolve()
        or root.resolve().parent != assets.resolve()
        or root.is_symlink()
        or root.is_junction()
    ):
        return "invalid"
    async with LOCK:
        if folder.exists():
            return "existing"
        if root.exists() and sum(1 for _ in root.iterdir()) >= 12:
            return "full"
        key = os.getenv(provider.upper() + "_API_KEY", "").strip()
        if not key:
            return "missing_key"
        cache = CACHE / (token + ".json")
        if cache.is_file() and time.time() - cache.stat().st_mtime < 86400:
            if cache.stat().st_size > 512000 or cache.is_symlink():
                return "invalid"
            candidates = json.loads(cache.read_text("utf8"))
        else:
            data = await request(provider, term=term, key=key)
            candidates = parse(provider, data)
            if key in json.dumps(candidates):
                return "invalid"
            CACHE.mkdir(parents=True, exist_ok=True)
            save(cache, candidates)
        if not isinstance(candidates, list):
            return "invalid"
        for candidate in candidates[:2]:
            if not valid_page(provider, candidate["source"]) or not valid_clip(provider, candidate["url"]):
                continue
            try:
                body = await request(provider, clip=candidate["url"])
                if await asyncio.to_thread(prepare, body, candidate, folder, provider, term):
                    return "pending"
            except (InvalidAction, aiohttp.ClientError, OSError, ValueError, subprocess.SubprocessError):
                continue
        return "no_match"


async def discover(assets, provider, term):
    try:
        return await stage(assets, provider, term)
    except (
        InvalidAction,
        aiohttp.ClientError,
        OSError,
        ValueError,
        TypeError,
        KeyError,
        AttributeError,
        IndexError,
        subprocess.SubprocessError,
    ):
        return "failed"
