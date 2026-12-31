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
    if brief.get("story_format"):
        lines.append("Cấu trúc đề xuất · " + brief["story_format"])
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
        if history.get("comparison"):
            lines.extend(
                [
                    "### So sánh bản nháp",
                    "Ưu tiên tổng điểm cao nhất. Nếu bằng điểm, giữ vòng trước. Các cột cảnh báo là số mục cần xem.",
                    "",
                    "| Vòng | Điểm | Từ mở đầu | Văn phong | Cặp có thể lặp ý | Lệch nhịp | Nguồn và nhận định | Lệch thời lượng đọc ước tính |",
                    "|---|---|---|---|---|---|---|---|",
                ]
            )
            for row in history["comparison"]:
                repeat = row["repeats"] if row["repeats"] is not None else "—"
                delta = "—" if row["deviation"] is None else f"{row['deviation']:+.0f}s"
                chosen = " ✓" if row["round"] == history["selected_round"] else ""
                lines.append(
                    f"| {row['round']}{chosen} | {row['score']} | {row['hook_words']} | {row['style']} | {repeat} | {row['pacing']} | {row['risks']} | {delta} |"
                )
            lines.append("")
    if q.get("idea_review") == "UNAVAILABLE":
        lines.append("Mô hình tìm câu khác từ nhưng gần nghĩa không khả dụng. Chỉ dùng quy tắc từ vựng.")
    elif q.get("idea_review") == "LIMITED":
        lines.append("Đã lấy mẫu tối đa 48 câu từ 160 câu đầu để so sánh ngữ nghĩa.")
    if q.get("idea_pairs"):
        lines.append("### Có thể lặp ý")
        for pair in q["idea_pairs"]:
            a, b = pair["scenes"]
            label = " · gợi ý ngữ nghĩa" if pair.get("method") == "semantic" else ""
            lines.append(
                f"- Cảnh {a} và {b}{label} · đối chiếu câu {pair['first']} và {pair['second']}. Giữ nếu đây là bước mới hoặc lời nhắc có chủ đích."
            )
        lines.append("")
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
    if q.get("semantic_review") == "UNAVAILABLE":
        lines.append("Không chạy được mô hình đối chiếu ngữ nghĩa cục bộ.")
    if q.get("semantic_review") == "LIMITED":
        lines.append("Đối chiếu ngữ nghĩa giới hạn ở 40 câu và 24 trích dẫn.")
    for n, item in enumerate(q["claims"], 1):
        lines.append(
            f"{n}. Cảnh {item['scene']} · {item['status']} · {item['text']} — " + ", ".join(item["urls"])
        )
        if item.get("quote_ids"):
            lines.append("   - Khớp nguyên văn " + ", ".join(f"#{i}" for i in item["quote_ids"]))
        elif item["status"] != "QUOTE_MATCH":
            lines.append(
                "   - Chưa xác minh câu này." + (" URL chỉ tham khảo cho cảnh." if item["urls"] else "")
            )
        if item.get("suggested_quote"):
            lines.append(f"   - Gợi ý đọc trích dẫn #{item['suggested_quote']} để kiểm tra nghĩa.")
            if item.get("compare"):
                lines.append("   - So sánh thêm · " + ", ".join(item["compare"]))
        for risk in item.get("risks", []):
            lines.append("   - Cần kiểm tra · " + risk)
    lines.extend(["", "## Trích dẫn gốc"])
    for number, fact in enumerate(brief["facts"], 1):
        lines.append(f"\n**#{number}**")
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
    for source in brief["sources"]:
        if source.get("published"):
            lines.append(f"- Ngày đăng do nguồn khai báo · {source['published']} · {source['url']}")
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
