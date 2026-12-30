"""Plan shots against measured narration. No topic dictionary, network or generated facts."""

import math
import re
from dataclasses import asdict, dataclass

from agents.production.pacing import cuts
from core.exceptions import InvalidAction
from services.media.actions import phases

TYPES = ("focus", "question", "steps", "contrast", "timeline", "detail")


@dataclass(frozen=True)
class Asset:
    strategy: str
    query: str


@dataclass(frozen=True)
class Motion:
    effect: str
    transition: str


@dataclass(frozen=True)
class Shot:
    start: float
    end: float
    visual: str
    layout: str
    title: str
    asset: Asset
    motion: Motion
    excerpt: str
    cut_at: str
    intent: str


@dataclass(frozen=True)
class Scene:
    index: int
    shots: list[Shot]


@dataclass(frozen=True)
class VisualPlan:
    scenes: list[Scene]
    version: int = 5


def classify(text, direction):
    match = re.match(r"^\[(\w+)\]\s*(.+)", direction)
    if match and match[1] in TYPES:
        return match[1], match[2]
    if "?" in text or "？" in text:
        return "question", direction
    if len(re.findall(r"\b[12]\d{3}\b", text)) >= 2:
        return "timeline", direction
    if re.search(r"\b(vs|versus|so với|whereas|trong khi)\b", text, re.I):
        return "contrast", direction
    if re.search(r"→|\b(bước|step|tiếp theo|sau đó|then|first)\b", text, re.I):
        return "steps", direction
    return ("detail" if re.search(r"\d", text) else "focus"), direction


def headline(text):
    """Choose a verbatim clause, favouring punctuation over arbitrary word limits."""
    text = " ".join(text.split()).strip(",;: ")
    if len(text) <= 55 and len(text.split()) <= 10:
        return text
    phrases = re.split(
        r"[,;:•。！？.!?]\s*|\s+(?:so that|because|such as|thay vì|chẳng hạn|bởi vì|để|khi|thì|rằng|nhưng|hoặc|và|thông qua|dựa trên|có thể|không chỉ|thực hiện|nếu|như)\s+",
        text,
        flags=re.I,
    )

    def merit(phrase):
        tokens = phrase.split()
        score = 30 - abs(30 - len(phrase))
        if any(word.isupper() or word.isdigit() for word in tokens):
            score += 10
        if re.search(
            r"^(?:đó|và|như|là|bạn|với|nó|thì|khi|mà|những|của|cho|này|the|and|or)\b|\b(?:một|có|được|của|để|việc|vào|những|các|là|trong|với|the|a|of)$",
            phrase,
            re.I,
        ):
            score -= 18
        return score

    candidates = [
        part.strip() for part in phrases if 7 <= len(part.strip()) <= 55 and len(part.split()) <= 10
    ]
    if candidates:
        return max(candidates, key=merit)
    # Prefer the sentence ending to an incomplete prefix.
    words = text.rstrip(".,;:").split()
    tail = " ".join(words[-9:])
    while len(tail) > 55 and " " in tail:
        tail = tail.split(" ", 1)[1]
    return tail[-55:] or text[:55]


def asset_intent(idea, layout):
    """Interpret the writer's semantic cue without executing free-form search syntax."""
    body, marker, cue = idea.rpartition("[")
    if marker and cue.endswith("]"):
        cue = cue[:-1].strip()
        if cue == "graphic":
            return body.strip(), Asset("graphic", "")
        kind, sep, phrase = cue.partition(":")
        phrase = " ".join(phrase.split())
        if (
            sep
            and kind in ("photo", "video")
            and 2 <= len(phrase.split()) <= 5
            and re.fullmatch(r"[A-Za-z][A-Za-z -]{2,69}", phrase)
        ):
            return body.strip(), Asset(kind, phrase)
        return body.strip(), Asset("graphic", "")
    if layout in ("timeline", "contrast") or re.search(r"[:/@\[\]]", idea):
        return idea, Asset("graphic", "")
    return idea, Asset("licensed_or_graphic", idea[:120])


def align_directions(ideas, excerpts):
    """Reserve unambiguous spoken anchors before allocating the remaining slots."""

    def words(text):
        return " " + " ".join(re.findall(r"\w+", text.casefold())) + " "

    phrases = [words(text) for text in excerpts]
    assigned = {}
    taken = set()
    anchors = []
    for i, idea in enumerate(ideas):
        label, sep, _ = re.sub(r"^\[\w+\]\s*", "", idea).partition(" :: ")
        if not sep or not label.strip():
            continue
        anchor = words(label)
        hits = [j for j, phrase in enumerate(phrases) if anchor.strip() and anchor in phrase]
        if len(hits) == 1:
            anchors.append((-len(anchor), i, hits[0]))
    for _, i, j in sorted(anchors):
        taken.add(i)  # Never move a conflicting anchor onto an unrelated sentence.
        if j not in assigned:
            assigned[j] = i
    if not assigned:
        return [ideas[i * len(ideas) // len(excerpts)] for i in range(len(excerpts))]
    remaining = iter(i for i in range(len(ideas)) if i not in taken)
    for j in range(len(excerpts)):
        if j not in assigned:
            assigned[j] = next(remaining, None)
    return [ideas[assigned[j]] if assigned[j] is not None else "" for j in range(len(excerpts))]


def direction(idea, layout, excerpt):
    """Never derive a public search term from private narration."""
    visual, asset = asset_intent(idea, layout)
    if asset.strategy in ("video", "photo"):
        return visual, asset, "action" if asset.strategy == "video" else "subject"
    if asset.strategy == "graphic" or not visual:
        return visual, Asset("graphic", ""), "diagram"
    if re.search(r"\b(sơ đồ|biểu đồ|mô phỏng|diagram|chart|animation)\b", visual, re.I):
        return visual, Asset("graphic", ""), "diagram"
    if re.search(
        r"\b(thao tác|chuyển động|quay chậm|time lapse|slow motion|footage|demonstration)\b", visual, re.I
    ):
        return visual, Asset("video", asset.query), "action"
    if re.search(r"\b(cận cảnh|ảnh chụp|close up|photograph)\b", visual, re.I):
        return visual, Asset("photo", asset.query), "subject"
    if layout == "steps" and re.search(r"\b(đầu tiên|sau đó|tiếp theo|first|then)\b", excerpt, re.I):
        return visual, asset, "sequence"
    return visual, asset, "context"


def direct(scenes, *, quiet=None):
    planned = []
    previous = None
    for index, scene in enumerate(scenes):
        start, end = scene["start"], scene["end"]
        duration = end - start
        if not (0 <= start < end and math.isfinite(end)) or (
            index and abs(start - scenes[index - 1]["end"]) > 0.001
        ):
            raise InvalidAction("Timeline không liên tục.")
        if end > 7200 or len(scenes) > 300:
            raise InvalidAction("Timeline quá dài.")
        ideas = [s.strip() for s in (scene.get("visual") or "").split("|") if s.strip()] or [""]
        count = max(math.ceil(duration / 6), min(max(round(duration / 4.8), len(ideas)), int(duration / 3)))
        text = scene["text"].strip()
        pair = phases(text)
        units = text.split()
        split_at = None
        if pair and 6 <= duration <= 12 and count <= 2:
            boundary = len(pair[0].split())
            if 0.30 <= boundary / len(units) <= 0.70:
                count = 2
                split_at = boundary
        compact = len(units) < count
        if compact:
            units = list(text)
        if not units:
            raise InvalidAction("Cảnh thiếu lời thoại.")
        boundaries = [0]
        for cut in range(1, count):
            if split_at is not None:
                boundaries.append(split_at)
                continue
            target = round(cut * len(units) / count)
            radius = max(1, round(0.32 * len(units) / count))
            marks = [
                j
                for j in range(max(boundaries[-1] + 1, target - radius), min(len(units), target + radius + 1))
                if units[j - 1].endswith((",", ";", ":", ".", "?", "!", "。", "？"))
            ]
            boundaries.append(min(marks, key=lambda j: abs(j - target), default=target))
        boundaries.append(len(units))
        shots = []
        excerpts = [
            ("" if compact else " ").join(units[a:b]).strip() or text
            for a, b in zip(boundaries, boundaries[1:])
        ]
        directions = align_directions(ideas, excerpts)
        if quiet is None:
            # Existing storyboard-only projects lack a recording. Keep their original edit grid.
            points = (
                [(start, "scene")]
                + [(start + duration * i / count, "grid") for i in range(1, count)]
                + [(end, "scene")]
            )
        else:
            points = cuts(start, end, excerpts, quiet)
        for i, excerpt in enumerate(excerpts):
            layout, idea = classify(excerpt, directions[i])
            # An optional model-suggested label is usable only if spoken verbatim.
            label, sep, description = idea.partition(" :: ")
            if sep and description:
                idea = description
            title = label if sep and 1 <= len(label) <= 48 and label in excerpt else headline(excerpt)
            if previous == layout == "focus" and not directions[i].startswith("[focus]"):
                layout = "detail"
            previous = layout
            idea, asset, intent = direction(idea, layout, excerpt)
            transition = (
                "sweep"
                if layout in ("contrast", "timeline", "question")
                else ("dissolve" if intent in ("subject", "context") else "ease")
            )
            visual = idea or title
            shots.append(
                Shot(
                    points[i][0],
                    points[i + 1][0],
                    visual,
                    layout,
                    title,
                    asset,
                    Motion("reveal" if layout in ("timeline", "steps") else "lift", transition),
                    excerpt,
                    points[i][1],
                    intent,
                )
            )
        planned.append(Scene(index, shots))
    if not planned:
        raise InvalidAction("Timeline trống.")
    return asdict(VisualPlan(planned))
