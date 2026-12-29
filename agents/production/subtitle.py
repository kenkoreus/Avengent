"""Scene-aligned captions. Inside a scene, estimate cue times by word count."""
import textwrap


def stamp(seconds):
    minutes, ms = divmod(round(seconds * 1000), 60000)
    hours, minutes = divmod(minutes, 60)
    return f"{hours:02}:{minutes:02}:{ms // 1000:02},{ms % 1000:03}"


def subtitles(rows, lines):
    cues = []
    for row, line in zip(rows, lines, strict=True):
        words = line.split()
        chunks = textwrap.wrap(" ".join(words), width=68, break_long_words=False, break_on_hyphens=False)
        offset = 0
        start = row["start"]
        for chunk in chunks:
            offset += len(chunk.split())
            end = row["start"] + (row["end"] - row["start"]) * offset / len(words)
            text = textwrap.fill(chunk.replace("<", "‹").replace(">", "›"), 37, break_long_words=False)
            cues.append(f"{len(cues)+1}\n{stamp(start)} --> {stamp(end)}\n{text}\n")
            start = end
    return "\n".join(cues)
