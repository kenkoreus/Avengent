"""Local Markdown rendering for current and legacy briefs."""


def timestamp(n):
    return f"{n // 60:02d}:{n % 60:02d}"


def markdown(brief, task, version):
    q = brief["quality"]
    lines = [
        f"# {brief['titles'][0]}",
        "",
        f"{task} · v{version} · {q['status']} · {q['score']}/100",
        "",
        f"Mục tiêu {timestamp(q['target_seconds'])} · Dựng {timestamp(q['planned_seconds'])} · "
        f"Đọc ước tính {timestamp(q['spoken_seconds'])} ({q['units']} đơn vị, {q['rate']}/phút).",
        "",
        "Điểm biên tập không xác nhận tính đúng sai. Thời lượng chưa đo qua TTS.",
        "",
        "## Cần kiểm tra",
    ]
    if q["deductions"]:
        lines.extend(
            ["Điểm trừ theo tiêu chí · " + " · ".join(f"{k} −{v}" for k, v in q["deductions"].items()), ""]
        )
    else:
        lines.append("Chưa phát hiện lỗi bằng các quy tắc tự động. Vẫn cần đọc đối chiếu từng câu.")
    if "improvement" in brief:
        history = brief["improvement"]
        scores = " → ".join(str(score) for score in history["scores"])
        lines.extend(
            [
                "",
                f"Điểm các bản nháp · {scores}",
                f"Chọn vòng {history['selected_round']} (0 là bản gốc) · {history['reason']}",
                "",
            ]
        )
    for issue in q["issues"]:
        prefix = f"Cảnh {issue['scene']} — " if issue["scene"] else ""
        lines.append(f"- {prefix}{issue['message']}")
    lines.extend("- " + s for s in brief["needs_verification"])
    lines.extend(
        [
            "",
            "## Người xem và mục tiêu",
            brief["audience"],
            "",
            brief["objective"],
            "",
            "## Mở đầu",
            brief["hook"],
        ]
    )
    for n, scene in enumerate(brief["scenes"], 1):
        lines.extend(
            [
                "",
                f"## Cảnh {n} · {scene['seconds']}s",
                scene["narration"],
                "",
                "Nguồn đề xuất " + ", ".join(scene["citations"]),
            ]
        )
    lines.extend(
        ["", "## Kế hoạch quay dự kiến", "", "| Thời gian | Cảnh | Hình ảnh | Lời đọc |", "|---|---|---|---|"]
    )
    for shot in brief["storyboard"]:
        cells = [
            timestamp(shot["start"]) + "–" + timestamp(shot["end"]),
            str(shot["scene"] or "Mở đầu"),
            shot["visual"],
            shot["narration"],
        ]
        lines.append("| " + " | ".join(c.replace("|", r"\|").replace("\n", " ") for c in cells) + " |")
    lines.extend(["", "## Đối chiếu từng câu", "Câu diễn giải cần người đọc xác minh với nguồn."])
    for n, item in enumerate(q["claims"], 1):
        lines.append(
            f"{n}. Cảnh {item['scene']} · {item['status']} · {item['text']} — " + ", ".join(item["urls"])
        )
    lines.extend(["", "## Trích dẫn gốc"])
    for fact in brief["facts"]:
        lines.extend(["", "> " + fact["quote"], "", fact["url"]])
    lines.extend(["", "## Nguồn và thời gian truy xuất", brief["search"]])
    for item in q.get("source_disagreements", []):
        lines.append(
            "- Cần so sánh "
            + ", ".join(item["reasons"])
            + " · "
            + item["context"]
            + " · "
            + " và ".join(item["urls"])
        )
    for url, signals in q.get("source_assessments", {}).items():
        lines.append(f"- {url} · " + ", ".join(signals))
    lines.extend(f"- {s['status']} · {s['fetched']} · {s['url']}" for s in brief["sources"])
    lines.extend(
        [
            "",
            "## Tiêu đề",
            *["- " + t for t in brief["titles"]],
            "",
            "## Thumbnail",
            brief["thumbnail"],
            "",
            "## Mô tả",
            brief["description"],
            "",
            ", ".join(brief["tags"]),
            "",
            "## Checklist",
            *["- [ ] " + c for c in brief["checklist"]],
        ]
    )
    return "\n".join(lines) + "\n"
