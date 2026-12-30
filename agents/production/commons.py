"""Find Commons stills with explicit, reviewable attribution."""

import asyncio
import html
import json
import re
import unicodedata
from hashlib import sha256

from yarl import URL

from core.exceptions import InvalidAction
from core.state import now
from services.research import http

API = "https://commons.wikimedia.org/w/api.php"
LICENSES = {"CC0": "publicdomain/zero/1.0", "CC BY 4.0": "licenses/by/4.0", "CC BY 3.0": "licenses/by/3.0"}


def candidate(page, *, video=False):
    info = (page.get("imageinfo") or [{}])[0]
    meta = info.get("extmetadata", {})

    def field(key):
        value = meta.get(key, {}).get("value", "")
        return " ".join(html.unescape(re.sub("<[^>]*>", " ", value)).split())

    license_name = field("LicenseShortName")
    artist = field("Artist")
    if not artist or re.fullmatch(r"(?:unknown author\s*)+|\[\d+\]", artist, re.I):
        return None
    if license_name not in LICENSES or field("Restrictions"):
        return None
    license_url = "https://creativecommons.org/" + LICENSES[license_name] + "/"
    if field("LicenseUrl").replace("http://", "https://").rstrip("/") != license_url.rstrip("/"):
        return None
    if video:
        if (
            info.get("mime") != "video/webm"
            or not 0 < info.get("size", 0) <= 8_000_000
            or not 0 < info.get("width", 0) <= 3840
            or not 0 < info.get("height", 0) <= 2160
        ):
            return None
    elif info.get("mime") not in ("image/jpeg", "image/png"):
        return None
    image = (None if video else info.get("thumburl")) or info.get("url", "")
    if not image.startswith("https://upload.wikimedia.org/"):
        return None
    return dict(
        page_id=page["pageid"],
        title=page["title"],
        author=artist,
        description=field("ImageDescription")[:500],
        credit=field("Credit"),
        attribution=field("Attribution"),
        license=license_name,
        license_url=license_url,
        image=image,
        width=info.get("thumbwidth" if not video and info.get("thumburl") else "width", 0),
        height=info.get("thumbheight" if not video and info.get("thumburl") else "height", 0),
        kind="video" if video else "image",
        source=f"https://commons.wikimedia.org/?curid={page['pageid']}",
        retrieved=now(),
    )


async def search(query, *, video=False):
    args = dict(
        action="query",
        format="json",
        formatversion=2,
        generator="search",
        gsrnamespace=6,
        gsrsearch=query + (" filetype:video" if video else " filetype:bitmap"),
        gsrlimit=25,
        prop="imageinfo",
        iiprop="url|mime|extmetadata|size",
        iiurlwidth=1920,
        iiextmetadatafilter="LicenseShortName|LicenseUrl|Artist|Credit|Attribution|Restrictions|ImageDescription",
    )
    for attempt in range(2):
        _, _, body = await http.fetch(str(URL(API).with_query(args)))
        data = json.loads(body)
        if attempt or "too busy" not in data.get("error", {}).get("info", "").lower():
            break
        await asyncio.sleep(2)
    if "error" in data:
        raise InvalidAction("Commons không xử lý được truy vấn. Hãy thử lại sau.")
    pages = sorted(data.get("query", {}).get("pages", []), key=lambda p: p.get("index", 0))
    items = [item for page in pages if (item := candidate(page, video=video))]
    # Keep search order for manual picks. Include higher resolution alternatives in the auto pool.
    return items[:5] + sorted(items[5:], key=resolution_tier, reverse=True)[:3]


async def download(item):
    if item.get("kind") == "video":
        _, mime, body = await http.fetch(item["image"], limit=8_000_000, commons_video=True)
        if mime != "video/webm" or not body.startswith(bytes.fromhex("1a45dfa3")):
            raise InvalidAction("WebM không hợp lệ.")
        return dict(item, file=sha256(body).hexdigest() + ".webm"), body
    _, mime, body = await http.fetch(item["image"], limit=8_000_000, commons_image=True)
    png = mime == "image/png"
    if not body.startswith(b"\x89PNG\r\n\x1a\n" if png else b"\xff\xd8\xff"):
        raise InvalidAction("Dữ liệu ảnh không hợp lệ.")
    name = sha256(body).hexdigest() + (".png" if png else ".jpg")
    return dict(item, file=name), body


def resolution_tier(item):
    width, height = item.get("width"), item.get("height")
    if not isinstance(width, int) or not isinstance(height, int):
        return 0
    return sum(width >= w and height >= h for w, h in ((1280, 720), (1920, 1080), (3840, 2160)))


def rank_choices(items, query, *, context="", action=False):
    """Only auto-select descriptive titles. Manual search retains all candidates."""

    def tokens(s):
        folded = unicodedata.normalize("NFD", s.casefold().replace("đ", "d"))
        clean = "".join(c for c in folded if not unicodedata.combining(c))
        return set(re.findall(r"[^\W_]{2,}", clean)) - {
            "the",
            "an",
            "of",
            "in",
            "on",
            "with",
            "and",
            "for",
            "photo",
            "video",
            "image",
            "file",
            "jpg",
            "jpeg",
            "png",
            "webm",
            "anh",
            "hinh",
            "canh",
            "cua",
            "va",
            "voi",
            "mot",
            "trong",
            "tren",
        }

    words = tokens(query)
    if not words:
        return []
    ranked = []
    related = tokens(context) - words
    # Explicit video cues name a subject and action. Require both in the metadata.
    reject = {
        "logo",
        "poster",
        "screenshot",
        "icon",
        "thumbnail",
        "infographic",
        "diagram",
        "flyer",
        "banner",
        "map",
        "drawing",
        "illustration",
        "portrait",
    } - words
    phrase = " ".join(re.findall(r"\w+", query.casefold().replace("_", " ")))
    for item in items:
        title = tokens(item.get("title") or "")
        description = tokens(item.get("description") or "")
        hits = words & title
        combined = words & (title | description)
        # Require title evidence, use description only as corroboration.
        if not any(not w.isnumeric() for w in hits) or len(combined) < max(
            min(2, len(words)), (len(words) + 1) // 2
        ):
            continue
        if any(w.isnumeric() and w not in combined for w in words):
            continue
        if action and (combined != words or title & reject):
            continue
        title_phrase = " ".join(re.findall(r"\w+", (item.get("title") or "").casefold().replace("_", " ")))
        score = (
            len(combined),
            len(related & (title | description)),
            phrase in title_phrase,
            len(hits),
            resolution_tier(item),
            -len(title - words),
        )
        ranked.append((score, item))
    return [item for _, item in sorted(ranked, key=lambda pair: pair[0], reverse=True)]
