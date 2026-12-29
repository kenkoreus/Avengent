"""Find Commons stills with explicit, reviewable attribution."""
import asyncio
import html
import json
import re
from hashlib import sha256

from yarl import URL

from core.exceptions import InvalidAction
from core.state import now
from services.research import http

API = "https://commons.wikimedia.org/w/api.php"
LICENSES = {"CC0": "publicdomain/zero/1.0", "CC BY 4.0": "licenses/by/4.0",
            "CC BY 3.0": "licenses/by/3.0"}


def candidate(page):
    info = (page.get("imageinfo") or [{}])[0]
    meta = info.get("extmetadata", {})

    def field(key):
        value = meta.get(key, {}).get("value", "")
        return " ".join(html.unescape(re.sub("<[^>]*>", " ", value)).split())

    license_name = field("LicenseShortName")
    artist = field("Artist")
    if license_name not in LICENSES or not artist or field("Restrictions"):
        return None
    license_url = "https://creativecommons.org/" + LICENSES[license_name] + "/"
    if field("LicenseUrl").replace("http://", "https://").rstrip("/") != license_url.rstrip("/"):
        return None
    if info.get("mime") not in ("image/jpeg", "image/png"):
        return None
    image = info.get("thumburl") or info.get("url", "")
    if not image.startswith("https://upload.wikimedia.org/"):
        return None
    return dict(page_id=page["pageid"], title=page["title"], author=artist,
                credit=field("Credit"), attribution=field("Attribution"),
                license=license_name, license_url=license_url, image=image,
                source=f"https://commons.wikimedia.org/?curid={page['pageid']}", retrieved=now())


async def search(query):
    args = dict(action="query", format="json", formatversion=2, generator="search",
                gsrnamespace=6, gsrsearch=query + " filetype:bitmap", gsrlimit=25, prop="imageinfo",
                iiprop="url|mime|extmetadata", iiurlwidth=1920,
                iiextmetadatafilter="LicenseShortName|LicenseUrl|Artist|Credit|Attribution|Restrictions")
    for attempt in range(2):
        _, _, body = await http.fetch(str(URL(API).with_query(args)))
        data = json.loads(body)
        if attempt or "too busy" not in data.get("error", {}).get("info", "").lower():
            break
        await asyncio.sleep(2)
    if "error" in data:
        raise InvalidAction("Commons không xử lý được truy vấn. Hãy thử lại sau.")
    pages = sorted(data.get("query", {}).get("pages", []), key=lambda p: p.get("index", 0))
    return [item for page in pages if (item := candidate(page))][:5]


async def download(item):
    _, mime, body = await http.fetch(item["image"], limit=8_000_000, commons_image=True)
    png = mime == "image/png"
    if not body.startswith(b"\x89PNG\r\n\x1a\n" if png else b"\xff\xd8\xff"):
        raise InvalidAction("Dữ liệu ảnh không hợp lệ.")
    name = sha256(body).hexdigest() + (".png" if png else ".jpg")
    return dict(item, file=name), body
