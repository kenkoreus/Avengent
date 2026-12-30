"""Prepare a local-only review page beside a rendered MP4."""

import argparse
import json
from pathlib import Path

from agents.production.preview import preview


def shot_notes(row):
    notes = []
    for i, shot in enumerate(row.get("shots", [])):
        if "intent" not in shot:
            continue
        media = row.get("asset") if not i else shot.get("selected")
        credit = (row.get("local") or {}).get("credit") or {}
        actual = (
            ("video" if media.get("kind") == "video" else "ảnh")
            if media
            else ("ảnh cục bộ" if credit.get("license", "generated") != "generated" else "đồ họa")
        )
        if media and media.get("kind") == "video" and "source_start" in media:
            offset = float(media["source_start"])
            actual += f" · nguồn {offset:.2f}–{offset + shot['end'] - shot['start']:.2f}s"
            if media.get("vision"):
                actual += " · CLIP"
        review = shot.get("graphic_review")
        if review and not media:
            note = {
                "review_repeat": "cần xem lại cảnh lặp",
                "review_conflict": "chỉ dẫn khác lời thoại",
                "review_missing": "chưa nhận diện minh họa",
                "alternate_subject": "đổi chủ thể để tránh lặp",
                "narrated_action": "minh họa hành động trong lời thoại",
            }.get(review["reason"])
            if note:
                actual += f" · {note}"
        notes.append(dict(start=shot["start"], cut=shot["cut_at"], intent=shot["intent"], actual=actual))
    return notes


def build(folder, *, storyboard=None):
    folder = Path(folder).resolve()
    if not (folder / "video.mp4").is_file():
        raise FileNotFoundError("video.mp4")
    board = json.loads((storyboard or folder / "storyboard.json").read_text("utf-8-sig"))
    report = json.loads((folder / "quality.json").read_text("utf8"))
    scenes = [
        dict(start=float(r["start"]), end=float(r["end"]), text=str(r.get("text", "")), shots=shot_notes(r))
        for r in board["scenes"]
    ]
    if not scenes or any(not 0 <= r["start"] < r["end"] for r in scenes):
        raise ValueError("Invalid scene timing")
    data = dict(
        scenes=scenes, revision=folder.name, score=report["score"], warnings=list(report.get("warnings", {}))
    )
    critic = folder / "critic.json"
    if critic.is_file():
        data["critic"] = json.loads(critic.read_text("utf8"))
    template = Path(__file__).with_name("review_local.html").read_text("utf8")
    body = template.replace("__REVIEW_DATA__", json.dumps(data, allow_nan=False).replace("<", r"\u003c"))
    page = folder / "review.html"
    page.write_text(body, "utf8")
    return page


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("--storyboard", type=Path)
    parser.add_argument("--srt", type=Path)
    cli = parser.parse_args()
    print(build(cli.folder, storyboard=cli.storyboard))
    print(preview(cli.folder, 8_000_000, srt=cli.srt))
