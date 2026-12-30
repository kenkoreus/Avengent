"""Prepare a local YouTube review package without contacting Google."""

import json
import textwrap

from agents.growth.thumbnail import cover
from agents.production.recording import narration
from agents.production.storyboard import save
from core.exceptions import InvalidAction


def chapters(rows, lines):
    marks = []
    end = rows[-1]["end"]
    for row, line in zip(rows, lines, strict=True):
        start = int(row["start"])
        if end - start < 10 or (marks and start - marks[-1][0] < 10):
            continue
        label = textwrap.shorten(line, width=65, placeholder="…")
        marks.append((start, f"{start // 60:02}:{start % 60:02} {label}"))
    return [m[1] for m in marks] if len(marks) >= 3 else []


def prepare(task, folder):
    try:
        brief = json.loads(task["script"])
    except ValueError:
        brief = {}
    if not isinstance(brief, dict):
        brief = {}
    board = json.loads((folder / "storyboard.json").read_text(encoding="utf-8"))
    lines = [r["text"] for r in board["scenes"]] if "audio_version" in board else narration(task["script"])
    titles = brief.get("titles") or [task["topic"]]
    title = " ".join(titles[0].split())[:100].strip()
    marks = chapters(board["scenes"], lines)
    credits = (folder / "credits.txt").read_text(encoding="utf-8")
    parts = [brief.get("description") or task["topic"]]
    if marks:
        parts.append("\n".join(marks))
    if credits != "Local title cards":
        parts.append("Credits\n" + credits)
    desc = "\n\n".join(parts)
    tags = []
    for tag in brief.get("tags", []):
        if tag and tag not in tags and len(",".join(tags + [tag])) + 2 * (len(tags) + 1) <= 480:
            tags.append(tag)

    def clean(s):
        return s.replace("<", "‹").replace(">", "›")

    meta = dict(title=clean(title), description=clean(desc), tags=[clean(t) for t in tags])
    if not title or len(meta["description"].encode()) > 5000:
        raise InvalidAction("Kiểm tra tiêu đề và rút gọn mô tả. Giữ đủ ghi công.")
    cover(title, folder / "thumbnail.jpg")
    save(folder / "youtube.json", meta)
    return meta
