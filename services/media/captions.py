"""Reusable timing, SRT formatting and readability checks for timed transcripts."""

import re
import textwrap
from collections import Counter
from dataclasses import dataclass
from math import isfinite

from core.exceptions import InvalidAction


@dataclass(frozen=True, slots=True)
class Segment:
    """Transcript interval in seconds."""

    start: float
    end: float
    text: str


def caption_transcript(segments):
    """Choose a readable SRT layout for contiguous speech starting at zero."""
    rows, lines = [], []
    previous = 0
    for segment in segments:
        if not all(map(isfinite, (segment.start, segment.end))) or not segment.text.strip():
            raise InvalidAction("Invalid transcript segment.")
        start, end = round(segment.start * 1000), round(segment.end * 1000)
        if start != previous or end <= start:
            raise InvalidAction("Expected continuous transcript timestamps.")
        rows.append(dict(start=segment.start, end=segment.end))
        lines.append(segment.text)
        previous = end
    if not rows:
        raise InvalidAction("Empty transcript.")
    return improve(rows, lines)


def stamp(seconds):
    minutes, ms = divmod(round(seconds * 1000), 60000)
    hours, minutes = divmod(minutes, 60)
    return f"{hours:02}:{minutes:02}:{ms // 1000:02},{ms % 1000:03}"


def subtitles(rows, lines, *, balanced=False):
    cues = []
    for row, line in zip(rows, lines, strict=True):
        words = line.split()
        chunks = textwrap.wrap(" ".join(words), width=68, break_long_words=False, break_on_hyphens=False)
        # Avoid flashing a final one-word cue after a long line.
        if len(chunks) > 1 and len(chunks[-1].split()) < 4:
            tail = (chunks[-2] + " " + chunks[-1]).split()
            split = min(range(1, len(tail)), key=lambda i: abs(i - len(tail) / 2))
            chunks[-2:] = [" ".join(tail[:split]), " ".join(tail[split:])]
        if balanced:
            # Dynamic programming: prefer two balanced lines and avoid orphan words.
            best = {len(words): (0, [])}
            for i in range(len(words) - 1, -1, -1):
                options = []
                for j in range(i + 1, min(i + 32, len(words)) + 1):
                    phrase = " ".join(words[i:j])
                    if len(phrase) > 66 and j > i + 1:
                        break
                    wrapped = textwrap.wrap(phrase, 36, break_long_words=False, break_on_hyphens=False)
                    if len(wrapped) > 2:
                        continue
                    tail, parts = best[j]
                    cost = 1 + ((len(phrase) - 52) / 45) ** 2 + (3 if j - i < 4 else 0)
                    if j < len(words) and phrase.endswith((".", ",", "?", ":", "!")):
                        cost -= 0.45
                    options.append((tail + cost, [phrase] + parts))
                best[i] = min(options, key=lambda option: option[0])
            chunks = best[0][1]
        offset = 0
        start = row["start"]
        for idx, chunk in enumerate(chunks):
            offset += len(chunk.split())
            end = row["start"] + (row["end"] - row["start"]) * offset / len(words)
            if balanced and len(chunks) > 1:
                duration = row["end"] - row["start"]
                floor = min(1.05, duration / len(chunks))
                end = min(row["end"] - floor * (len(chunks) - idx - 1), max(start + floor, end))
                if idx == len(chunks) - 1:
                    end = row["end"]
            text = textwrap.fill(chunk.replace("<", "‹").replace(">", "›"), 37, break_long_words=False)
            cues.append(f"{len(cues) + 1}\n{stamp(start)} --> {stamp(end)}\n{text}\n")
            start = end
    return "\n".join(cues)


def timestamp(value):
    h, m, s, ms = map(int, re.split("[:,]", value))
    return ((h * 60 + m) * 60 + s) * 1000 + ms


def inspect_srt(body, rows, lines):
    cues = body.strip().split("\n\n")
    end = 0
    words = []
    edges = set()
    counts = Counter()
    for n, cue in enumerate(cues, 1):
        index, timing, *parts = cue.splitlines()
        a, b = map(timestamp, timing.split(" --> "))
        if int(index) != n or a != end or b <= a:
            raise InvalidAction("Mốc phụ đề không hợp lệ.")
        edges.add(b)
        end = b
        text = " ".join(parts)
        words.extend(text.split())
        if b - a < 1000:
            counts["brief"] += 1
        if len(parts) > 2 or max(map(len, parts)) > 40:
            counts["overflow"] += 1
        if len(text) * 1000 > 22 * (b - a):
            counts["fast"] += 1
    if words != " ".join(lines).replace("<", "‹").replace(">", "›").split() or any(
        round(row["end"] * 1000) not in edges for row in rows
    ):
        raise InvalidAction("Phụ đề lệch lời thoại hoặc cảnh.")
    cost = 5 * counts["overflow"] + 2 * counts["brief"] + counts["fast"]
    return dict(cues=len(cues), warnings=dict(counts), penalty=cost)


def improve(rows, lines):
    versions = []
    for balanced in (False, True):
        body = subtitles(rows, lines, balanced=balanced)
        rating = inspect_srt(body, rows, lines)
        versions.append((rating, body))
        if not rating["penalty"]:
            break
    winner = min(range(len(versions)), key=lambda i: versions[i][0]["penalty"])
    return versions[winner][1], dict(attempts=[v[0] for v in versions], selected=winner)
