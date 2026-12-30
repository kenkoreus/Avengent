"""Offline shot selection from an explicitly cleared, project-scoped media catalog."""

import hashlib
import io
import json
import re
import subprocess
from pathlib import Path

from PIL import Image

from agents.production.commons import rank_choices
from agents.production.editor import binary
from agents.production.storyboard import save
from core.exceptions import InvalidAction
from services.media import vision
from services.media.context import prompt_for


def catalog(folder):
    assets = folder.parents[1] / "assets"
    items = _read_catalog(assets, folder.parents[1])
    stock = assets / "stock"
    if (
        stock.is_dir()
        and assets.resolve().parent == folder.parents[1].resolve()
        and not stock.is_symlink()
        and not stock.is_junction()
    ):
        for pack in sorted(stock.iterdir()):
            if not re.fullmatch("[0-9a-f]{64}", pack.name) or pack.is_symlink() or pack.is_junction():
                continue
            if len(items) >= 64:
                break
            try:
                items.extend(_read_catalog(pack, stock)[: 64 - len(items)])
            except (InvalidAction, ValueError, OSError):
                continue
    links = assets / "packs.json"
    if not links.is_file():
        return items
    if (
        assets.resolve().parent != folder.parents[1].resolve()
        or links.resolve().parent != assets.resolve()
        or links.stat().st_size > 4096
    ):
        raise InvalidAction("Invalid media pack list")
    names = json.loads(links.read_text("utf-8-sig"))
    if (
        not isinstance(names, list)
        or len(names) > 32
        or any(not isinstance(n, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", n) for n in names)
    ):
        raise InvalidAction("Invalid media pack name")
    root = folder.parents[3] / "_footage"
    if root.resolve().parent != folder.parents[3].resolve() or root.is_symlink() or root.is_junction():
        raise InvalidAction("Invalid media pack directory")
    for name in dict.fromkeys(names):
        pack = root / name
        if pack.is_symlink() or pack.is_junction():
            raise InvalidAction("Invalid media pack directory")
        items.extend(_read_catalog(pack, root))
        if len(items) > 64:
            raise InvalidAction("Limit 64 approved assets")
    return items


def _read_catalog(assets, parent):
    manifest = assets / "library.json"
    if not manifest.is_file():
        return []
    if (
        assets.resolve().parent != parent.resolve()
        or manifest.resolve().parent != assets.resolve()
        or manifest.stat().st_size > 128000
    ):
        raise InvalidAction("Thư viện tư liệu nằm ngoài dự án hoặc quá lớn.")
    entries = json.loads(manifest.read_text("utf-8-sig"))
    if not isinstance(entries, list) or len(entries) > 64:
        raise InvalidAction("library.json cần là danh sách tối đa 64 tệp.")
    items = []
    for row in entries:
        if not isinstance(row, dict) or row.get("approved") is not True:
            continue
        if not all(
            isinstance(row.get(k), str) and 0 < len(row[k].strip()) <= 350
            for k in ("file", "title", "creator", "source", "license")
        ):
            continue
        name = row["file"]
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,100}\.(?:webm|png|jpe?g)", name, re.I):
            continue
        path = assets / name
        if not path.is_file() or path.resolve().parent != assets.resolve() or path.stat().st_size > 8000000:
            continue
        if row["license"] in ("pexels", "pixabay"):
            from services.media.stock import valid_page

            if not valid_page(row["license"], row["source"]):
                continue
        elif row["license"] not in ("owned", "CC0-1.0", "CC-BY-4.0", "NASA-media"):
            continue
        if row["license"] == "NASA-media" and not row["source"].startswith(
            ("https://images.nasa.gov/details/", "https://images-assets.nasa.gov/")
        ):
            continue
        if row["license"] == "CC-BY-4.0" and not row["source"].startswith("https://"):
            continue
        items.append(
            dict(
                path=path,
                title=row["title"],
                approved_query=row.get("requested_query")
                if row["license"] in ("pexels", "pixabay") and isinstance(row.get("requested_query"), str)
                else None,
                description=row["description"][:500] if isinstance(row.get("description"), str) else "",
                author=row["creator"],
                source=row["source"],
                license=row["license"],
                license_url={
                    "CC-BY-4.0": "https://creativecommons.org/licenses/by/4.0/",
                    "pexels": "https://www.pexels.com/license/",
                    "pixabay": "https://pixabay.com/service/license-summary/",
                    "NASA-media": "https://www.nasa.gov/nasa-brand-center/images-and-media/",
                }.get(row["license"], ""),
                kind="video" if path.suffix.lower() == ".webm" else "image",
                origin="library",
            )
        )
    return items


def inspect(item):
    info = dict(item)
    path = info.pop("path")
    body = path.read_bytes()
    if re.fullmatch(r"[a-f0-9]{64}", path.stem) and hashlib.sha256(body).hexdigest() != path.stem:
        raise ValueError("Media changed")
    if not body or len(body) > 8000000:
        raise ValueError("Size")
    if info["kind"] == "video":
        data = json.loads(
            subprocess.run(
                [
                    binary("ffprobe"),
                    "-v",
                    "error",
                    "-protocol_whitelist",
                    "pipe",
                    "-f",
                    "matroska",
                    "-select_streams",
                    "v:0",
                    "-show_entries",
                    "stream=codec_name,width,height:format=duration",
                    "-of",
                    "json",
                    "pipe:0",
                ],
                input=body,
                capture_output=True,
                timeout=10,
                check=True,
            ).stdout
        )
        (stream,) = data["streams"]
        w, h = stream["width"], stream["height"]
        duration = float(data["format"].get("duration", 0))
        if (
            stream["codec_name"] not in ("vp8", "vp9", "av1")
            or not 0 < duration <= 120
            or w > 3840
            or h > 2160
        ):
            raise ValueError("Unsupported WebM")
        info["seconds"] = duration
    else:
        with Image.open(io.BytesIO(body), formats=["JPEG", "PNG"]) as image:
            w, h = image.size
            if w * h > 24000000:
                raise ValueError("Too large")
            image.verify()
    if w < 1280 or h < 720:
        raise ValueError("Below HD")
    digest = hashlib.sha256(body).hexdigest()
    return dict(
        info, width=w, height=h, file=digest + path.suffix.lower(), page_id=-int(digest[:14], 16)
    ), body


def windows(seconds, duration):
    """Avoid near-identical windows when little footage is available."""
    extra = round(seconds - duration, 3)
    if extra < -0.04:
        return ()
    if extra < 0.5:
        return (0.0,)
    if extra < 2:
        return (0.0, extra)
    return (0.0, round(extra / 2, 3), extra)


def excerpts(candidate, body, duration):
    video = candidate["kind"] == "video"
    starts = windows(candidate["seconds"], duration) if video else (0.0,)
    for offset in starts:
        detail = vision.inspect_source(body, video, duration, offset)
        if detail["state"] != "ok" or (video and not detail.get("motion")):
            continue
        yield dict(candidate, detail=detail, source_start=offset, windows_checked=len(starts)), body


def spread(targets):
    """Reserve scarce footage choices across the timeline, then backfill misses."""
    motion = [
        slot
        for slot in targets
        if not slot.get("asset")
        and not slot.get("pinned")
        and (slot["shot"].get("asset") or {}).get("strategy") == "video"
    ]
    if len(motion) <= 3:
        return targets
    anchors = [motion[0], motion[len(motion) // 2], motion[-1]]
    keys = {s["key"] for s in anchors}
    return anchors + [slot for slot in targets if slot["key"] not in keys]


def choose_local(folder, slots, targets, *, trial=False, excluded=()):
    """Keep manual choices and graphic cues. Spend at most three clips per edit."""
    items = catalog(folder)
    if not items:
        return 0
    used = {Path(s["asset"]["file"]).stem for s in slots if s.get("asset")}
    replaced = {s["key"] for s in targets} if trial else set()
    videos = sum((s.get("asset") or {}).get("kind") == "video" for s in slots if s["key"] not in replaced)
    rejected = set()
    saved = 0
    budget = 32
    for slot in spread(targets):
        shot = slot["shot"]
        intent = shot.get("asset") or {}
        strategy = intent.get("strategy")
        term = intent.get("query", "").strip()
        target = folder / f"scene-{slot['key']}.json"
        if (
            slot.get("asset")
            or slot.get("pinned")
            or (target.exists() and not trial)
            or not term
            or strategy == "graphic"
        ):
            continue
        duration = shot["end"] - shot["start"]
        motion = strategy == "video"
        for kind in ("video", "image") if motion and videos < 3 else ("image",):
            options = rank_choices(
                [m for m in items if m["kind"] == kind and m["path"] not in rejected],
                term,
                context=shot.get("excerpt", ""),
                action=motion,
            )
            # An explicitly reviewed stock match is scoped to its exact public query.
            if kind == "video":
                exact = [
                    m
                    for m in items
                    if m["kind"] == kind
                    and m["path"] not in rejected
                    and (m.get("approved_query") or "").casefold() == " ".join(term.split()).casefold()
                ]
                options = exact + [m for m in options if m not in exact]
            pool = []
            seen = set()
            for item in options:
                if not budget or len(seen) >= 3:
                    break
                budget -= 1
                try:
                    candidate, body = inspect(item)
                    stem = Path(candidate["file"]).stem
                    if (
                        candidate["file"] in excluded
                        or stem in used
                        or stem in seen
                        or candidate.get("seconds", duration) + 0.04 < duration
                    ):
                        continue
                    valid = list(excerpts(candidate, body, duration))
                    if not valid:
                        continue
                except (
                    OSError,
                    ValueError,
                    KeyError,
                    subprocess.SubprocessError,
                    Image.DecompressionBombError,
                ):
                    rejected.add(item["path"])
                    continue
                seen.add(stem)
                pool.extend(valid)
            if not pool:
                continue
            pool.sort(
                key=lambda pair: (
                    min(pair[0]["width"] / 1920, pair[0]["height"] / 1080, 1),
                    pair[0]["detail"]["edge_score"],
                ),
                reverse=True,
            )
            choice, body = pool[0]
            method = "metadata"
            spoken = slot.get("narration")
            prompt = prompt_for(slot, slots) if spoken and vision.multilingual() else term
            if isinstance(prompt, dict) and kind == "video":
                from services.media.actions import phases

                if pair := phases(spoken):
                    prompt["sequence"] = pair
            if isinstance(prompt, dict) or (len(pool) > 1 and term.isascii()):
                (choice, body), method = vision.choose(pool, prompt, duration)
                if method == "context_conflict":
                    continue
            if target.exists() and not trial:
                break
            choice["selection"] = method
            dest = folder / choice["file"]
            if dest.is_symlink() or dest.resolve().parent != folder.resolve():
                raise InvalidAction("Tệp đích không hợp lệ.")
            if not dest.exists():
                with dest.open("xb") as f:
                    f.write(body)
            elif dest.read_bytes() != body:
                raise InvalidAction("Tệp tư liệu đã thay đổi.")
            if not trial:
                save(target, choice)
            slot["asset"] = choice
            used.add(dest.stem)
            saved += 1
            videos += int(kind == "video")
            break
    return saved
