"""Cross-check the timed transcript against the script and sampled media. No ASR."""

import math
import re
import unicodedata
from statistics import median

from services.media.captions import timestamp


def words(text):
    return re.findall(r"\w+", unicodedata.normalize("NFC", text).casefold())


def read_cues(body):
    cues = []
    for index, block in enumerate(re.split(r"\n\s*\n", body.strip()), 1):
        number, timing, *lines = block.splitlines()
        a, b = map(timestamp, timing.split(" --> "))
        text = " ".join(lines).strip()
        if int(number) != index or not text or a < 0 or a >= b or (cues and a < cues[-1][1]):
            raise ValueError("Invalid cue")
        cues.append((a, b, text))
    return cues


def captions(folder, board, issue):
    path = folder / "voice.srt"
    if not path.is_file():
        return [], dict(status="missing", checked=0), []
    try:
        cues = read_cues(path.read_text("utf-8-sig").replace("\r\n", "\n"))
    except (ValueError, OSError):
        return [], dict(status="invalid", checked=0), [issue("caption_invalid", 0)]
    flags = []
    checked = 0
    for scene in board["scenes"]:
        start, end = round(scene["start"] * 1000), round(scene["end"] * 1000)
        key = str(scene["scene"])
        matching = [(a, b, text) for a, b, text in cues if start <= (a + b) / 2 < end]
        if (
            not matching
            or abs(matching[0][0] - start) > 150
            or abs(matching[-1][1] - end) > 150
            or any(nxt[0] - prev[1] > 150 for prev, nxt in zip(matching, matching[1:]))
        ):
            flags.append(issue("caption_timing", start / 1000, key))
        if scene.get("text"):
            checked += 1
            if words(scene["text"]) != words(" ".join(c[2] for c in matching)):
                flags.append(issue("caption_text", start / 1000, key))
    return cues, dict(status="checked", checked=checked, total=len(board["scenes"]), cues=len(cues)), flags


def sample_times(shot):
    return [shot["start"] + (shot["end"] - shot["start"]) * p for p in (0.22, 0.5, 0.78)]


def cue_queries(cues, shots):
    # One text embedding per distinct active caption, reusing the same image batch.
    texts = []
    refs = []
    for shot in shots:
        for at in sample_times(shot):
            text = next((text for a, b, text in cues if a <= round(at * 1000) < b), None)
            if text and text not in texts:
                texts.append(text)
            refs.append(texts.index(text) if text else None)
    return texts, refs


def score_cues(rows, refs, candidates, report, issue):
    if len(refs) != 3 * len(candidates) or any(
        len(row) != len(refs) or not all(map(math.isfinite, row)) for row in rows
    ):
        raise ValueError("Invalid caption scores")
    flags = []
    for i, (key, at, _) in enumerate(candidates):
        scores = []
        alternatives = []
        for col in range(3 * i, 3 * i + 3):
            ref = refs[col]
            if ref is None:
                continue
            row = rows[ref]
            scores.append(row[col])
            # Compare the same caption across shots. Require a consistent alternative.
            others = [
                (median(row[j * 3 : j * 3 + 3]), j)
                for j in range(len(candidates))
                if j != i and ref not in refs[j * 3 : j * 3 + 3]
            ]
            if others:
                best, j = max(others)
                if best - row[col] > 0.065:
                    alternatives.append(j)
        if scores:
            report["observations"][key].update(
                caption_similarity=round(median(scores), 4), caption_frames=len(scores)
            )
        if len(alternatives) >= 2 and len(set(alternatives)) == 1:
            flags.append(dict(issue("caption_visual", at, key), alternative=candidates[alternatives[0]][0]))
    return flags
