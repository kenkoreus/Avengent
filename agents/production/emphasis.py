"""Estimate short phrase boundaries on the narration waveform, never the music mix."""

import audioop
import wave
from bisect import bisect_left
from itertools import accumulate

from agents.production.quality import timestamp
from agents.production.voice import spoken

HEADER = """[Script Info]
ScriptType: v4.00+
PlayResX: 1920
PlayResY: 1080
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Narration,Segoe UI,59,&H00FFFFFF,&H00FFFFFF,&H00140905,&H90000000,-1,0,0,0,100,100,0,0,1,3,1,2,100,100,55,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


def clock(cs):
    minutes, rest = divmod(cs, 6000)
    return f"{minutes // 60}:{minutes % 60:02}:{rest // 100:02}.{rest % 100:02}"


def energy(src, start, end):
    """Read this cue only. Return one RMS value per centisecond."""
    rate = src.getframerate()
    stride = src.getsampwidth() * src.getnchannels()
    first = round(rate * start / 100)
    src.setpos(min(first, src.getnframes()))
    data = src.readframes(round(rate * end / 100) - first)
    edges = [(round(rate * i / 100) - first) * stride for i in range(start, end + 1)]
    return [audioop.rms(data[a:b], src.getsampwidth()) for a, b in zip(edges, edges[1:])]


def phrases(words, levels):
    """Partition in centiseconds. Bias toward punctuation and nearby energy minima."""
    length = len(levels)
    n = len(words)
    count = max(1, min(6, length // 36, round(n / 3)))
    if count == 1:
        return [(0, length, 0, n)]
    weights = [len(spoken(w).split()) for w in words]
    beats = list(accumulate(weights, initial=0))
    stops = [0]
    for i in range(1, count):
        target = n * i / count
        possible = range(stops[-1] + 1, n - (count - i) + 1)
        stops.append(
            min(
                possible,
                key=lambda j: (
                    abs(j - target) - (1.3 if words[j - 1].endswith((",", ";", ".", "!", "?", ":")) else 0)
                ),
            )
        )
    stops.append(n)
    # Compress long pauses in the speech clock without losing the sentence duration.
    ref = max(1, max(levels) * 0.095)
    mass = list(accumulate((0.12 + min(1, v / ref) for v in levels), initial=0))
    edges = [0]
    for i, j in enumerate(stops[1:-1], 1):
        desired = mass[-1] * beats[j] / beats[-1]
        target = bisect_left(mass, desired)
        if target and desired - mass[target - 1] <= mass[target] - desired:
            target -= 1
        low = edges[-1] + 26
        high = length - 26 * (count - i)
        target = max(low, min(high, target))

        def cost(k):
            quiet = sum(levels[k - 2 : k + 2]) / (4 * ref)
            return min(quiet, 1) + abs(k - target) / 15

        edges.append(min(range(max(low, target - 15), min(high, target + 15) + 1), key=cost))
    edges.append(length)
    return [(edges[i], edges[i + 1], stops[i], stops[i + 1]) for i in range(count)]


def highlighted(body, audio, aligned=None):
    events = []
    replace = str.maketrans({"\\": "＼", "{": "｛", "}": "｝"})
    with wave.open(str(audio), "rb") as src:
        for index, block in enumerate(body.strip().split("\n\n")):
            _, timing, *lines = block.splitlines()
            start, end = (round(timestamp(x) / 10) for x in timing.split(" --> "))
            if end <= start:
                continue
            words = " ".join(lines).translate(replace).split()
            breaks = set(accumulate(len(line.split()) for line in lines))
            groups = (aligned or {}).get(index) or phrases(words, energy(src, start, end))
            previous = None
            for lo, hi, a, b in groups:
                # Crossfade color only, keeping the glyph metrics and line breaks fixed.
                fade = min(90, (hi - lo) * 5)
                gold = r"\1c&H9DFFE3&"
                white = r"\1c&HFFFFFF&"
                parts = []
                for j, w in enumerate(words):
                    if j:
                        parts.append(r"\N" if j in breaks else " ")
                    if j == a:
                        if previous is None:
                            parts.append("{" + gold + "}")
                        else:
                            parts.append(r"{\t(0," + str(fade) + "," + gold + ")}")
                    elif previous and j == previous[0]:
                        parts.append("{" + gold + r"\t(0," + str(fade) + "," + white + ")}")
                    parts.append(w)
                    if j == b - 1 or (previous and j == previous[1] - 1):
                        parts.append(r"{\r}")
                previous = (a, b)
                events.append(
                    f"Dialogue: 0,{clock(start + lo)},{clock(start + hi)},Narration,,0,0,0,," + "".join(parts)
                )
    return HEADER + "\n".join(events) + "\n", len(events)
