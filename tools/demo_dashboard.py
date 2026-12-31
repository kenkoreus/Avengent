"""Build the local viewer snapshot and link the existing Sprint 9 admin demo."""

import json
import re
import shutil
from html import escape
from pathlib import Path

from tools.review_local import build

ROOT = Path(__file__).resolve().parents[1]


def card(page, link, title, group):
    folder = page.parent
    quality = json.loads((folder / "quality.json").read_text("utf8"))
    critic = json.loads((folder / "critic.json").read_text("utf8"))
    board = json.loads((folder / "storyboard.json").read_text("utf8"))
    minutes, seconds = divmod(round(board["scenes"][-1]["end"]), 60)
    flags = len(critic["issues"])
    source = escape(link.removesuffix("review.html") + "video.mp4")
    return f"""<article data-group="{group}" data-flags="{flags}">
    <video controls preload="metadata" src="{source}#t=0.2"></video>
    <h3>{escape(title)}</h3>
    <small>{minutes:02}:{seconds:02} · Kỹ thuật {quality["score"]}/100 · {flags} cảnh báo</small>
    <a href="{escape(link)}">Xem và góp ý →</a></article>"""


def generate(root):
    folder = root / "reports/sprint9"
    folder.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(Path(__file__).with_name("midnight.css"), folder / "midnight.css")
    logo = ROOT / "assets/brand/avengent.png"
    shutil.copyfile(logo, folder / logo.name)
    template = Path(__file__).with_name("activity.html").read_text("utf8")
    (folder / "index.html").write_text(template.replace("../assets/brand/avengent.png", logo.name), "utf8")
    admin = folder / "admin.html"
    manifest = folder / "reviews.json"
    if manifest.is_file():
        cards = []
        for item in json.loads(manifest.read_text("utf8")):
            if item["group"] not in {"short", "long", "compare"}:
                raise ValueError("Invalid review group")
            link = item["link"]
            if not re.fullmatch(r"(?:[.][.]/(?:demo-critic|sprint9-long)/)?[a-z0-9-]+/review[.]html", link):
                raise ValueError("Invalid review link")
            page = (folder / link).resolve()
            if not page.is_relative_to((root / "reports").resolve()):
                raise ValueError("Review outside reports")
            cards.append(card(page, link, item["title"], item["group"]))
        template = Path(__file__).with_name("admin_midnight.html").read_text("utf8")
        admin.write_text(template.replace("__CARDS__", "\n".join(cards)), "utf8")
    if not admin.is_file():
        return 0
    links = re.findall(r'href="([^"]+/review\.html)"', admin.read_text("utf8"))
    for link in links:
        page = (folder / link).resolve()
        if not page.is_relative_to((root / "reports").resolve()):
            raise ValueError("Review outside reports")
        build(page.parent, back=admin)
    return len(links)


if __name__ == "__main__":
    print("Linked admin reviews:", generate(ROOT))
