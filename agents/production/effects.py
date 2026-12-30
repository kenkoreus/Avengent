"""Local non-musical transition noise, sparse and quieter than narration."""

import math
import random
import wave
from array import array

RATE = 24000


def whooshes(path, shots):
    rng = random.Random(54)
    cursor = count = 0
    with wave.open(str(path), "wb") as target:
        target.setparams((1, 2, RATE, 0, "NONE", ""))
        for shot in shots[1:]:
            center = round(shot["start"] * RATE)
            if center < RATE // 2 or count and center - cursor < 4 * RATE:
                continue
            edge = shot.get("blend_edge")
            speed = max(abs(edge["dx"]), abs(edge["dy"])) if edge else 0
            size = round(RATE * (0.18 + 0.02 * edge["frames"] if edge else (0.28 if count % 2 else 0.36)))
            if edge:
                center += round(
                    (1 if edge["side"] == "entry" else -1)
                    * RATE
                    * (edge["frames"] - 2 * edge.get("extra", 0))
                    / 60
                )
            start = center - size // 2
            while cursor < start:
                gap = min(RATE, start - cursor)
                target.writeframesraw(bytes(gap * 2))
                cursor += gap
            low = slow = 0.0
            samples = array("h")
            for i in range(size):
                envelope = math.sin(math.pi * i / size) ** 3
                low += (rng.uniform(-1, 1) - low) * (0.09 + 0.26 * envelope)
                slow += (low - slow) * (0.04 + speed * 0.015 if edge else 0.06)
                samples.append(round(2100 * (low - slow) * envelope))
            target.writeframesraw(samples.tobytes())
            cursor += size
            count += 1
    return count
