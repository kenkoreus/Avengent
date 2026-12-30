"""Scene-aligned captions. Inside a scene, estimate cue times by word count."""

import textwrap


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
