"""Private demo, existing reviewed Pixabay excerpts and local speech only."""

import asyncio
import hashlib
import json
import shutil
import tempfile
from pathlib import Path
from types import SimpleNamespace

from agents.production import motion_art
from agents.production.editor import render
from agents.production.storyboard import media_slots, save, storyboard
from infrastructure.repositories import Store
from services.media.library import choose_local
from services.media.stock import digest
from services.tts.engine import generate_scenes
from tools.review_local import build
from workflows.production_graph import render_voice_job
from workflows.visual_graph import visual_tick

OUT = Path("reports/demo-coffee").resolve()
SCRIPT = [
    ("Bạn có biết, hạt cà phê nằm bên trong một quả mọng đỏ?", "fruit", None),
    (
        "Sau khi sơ chế và phơi khô, hạt được rang cho dậy mùi thơm.",
        "roast",
        ("coffee beans roasting", "45358", "roasted coffee beans"),
    ),
    ("Hạt được xay nhỏ, để nước tiếp xúc với nhiều bề mặt hơn.", "mill", None),
    (
        "Bột cà phê vừa xay rơi thẳng vào chiếc tay cầm này.",
        "handle",
        ("coffee grinder", "69546", "barista espresso portafilter"),
    ),
    ("Dưới áp suất, nước nóng đi qua lớp bột, cuốn theo các chất hòa tan.", "filter", None),
    (
        "Và đây là khoảnh khắc mình thích nhất. Những giọt cà phê đầu tiên.",
        "pour",
        ("espresso extraction", "139158", "espresso extraction"),
    ),
]


async def voice():
    items = [dict(index=i, text=text) for i, (text, _, _) in enumerate(SCRIPT)]
    if not (OUT / "speech").exists():
        await generate_scenes(items, OUT / "speech")
        save(OUT / "lines.json", items)
    previous = json.loads((OUT / "lines.json").read_text("utf8"))
    for item in items:
        i = item["index"]
        if item in previous:
            audio_paths[i] = OUT / "speech" / f"{i + 1:03}.wav"
        else:
            key = hashlib.sha256(item["text"].encode()).hexdigest()[:16]
            target = OUT / "revisions" / key
            if not target.exists():
                await generate_scenes([item], target)
            audio_paths[i] = target / "001.wav"


audio_paths = {}


async def cached(items, output_dir, *, checkpoint_dir):
    import wave

    for item in items:
        i = item["index"]
        with (
            wave.open(str(audio_paths[i]), "rb") as src,
            wave.open(str(checkpoint_dir / f"{i:03}.wav"), "wb") as dst,
        ):
            dst.setparams(src.getparams())
            dst.writeframes(
                bytes(9600) + src.readframes(src.getnframes()) + bytes(57600 if i == 5 else 24000)
            )


async def demo(root):
    from unittest.mock import patch

    from tools import coffee_art

    async def delivered(*args):
        return SimpleNamespace(id=1)

    db = Store(root / "demo.sqlite3")
    db.setup()
    key = db.create(1, "Từ hạt đến ly cà phê", "")
    cues = []
    folder = root / key / "visuals/assets"
    folder.mkdir(parents=True)
    catalog = []
    for _, art, clip in SCRIPT:
        if not clip:
            cues.append(f"[focus] {art} [graphic]")
            continue
        query, expected, title = clip
        source = OUT / "stock" / digest("pixabay", query)
        row = json.loads((source / "library.json").read_text("utf8"))[0]
        if row["source"] != "https://pixabay.com/videos/id-" + expected + "/":
            raise ValueError("Review changed footage before demo")
        shutil.copyfile(source / row["file"], folder / row["file"])
        catalog.append(dict(row, approved=True, title=title, requested_query=title))
        cues.append(f"[detail] {art} [video: {title}]")
    save(folder / "library.json", catalog)
    body = dict(
        hook=SCRIPT[0][0],
        thumbnail=cues[0],
        scenes=[dict(narration=t[0], visual=v) for t, v in zip(SCRIPT[1:], cues[1:])],
    )
    db.submit(key, 1, json.dumps(body, ensure_ascii=False), 2)
    db.decide(key, 1, 1, "approve", voice=True)
    await render_voice_job(db, root, db.claim_voice(), cached)
    db.decide_voice(key, 1, 1, "approve")
    original = motion_art.render

    def draw(name, p, t, variant):
        return coffee_art.render(name, p, t, variant) if name in art_names else original(name, p, t, variant)

    art_names = {a: a for _, a, c in SCRIPT if not c}
    with patch.dict(motion_art.CUES, art_names), patch.object(motion_art, "render", draw):
        for _ in range(2):
            await visual_tick(db, root, delivered)
        args = db, root, 1, key
        source, board = storyboard(*args)
        slots = list(media_slots(board))
        print([(s["shot"].get("motif"), s["shot"]["asset"]) for s in slots], flush=True)
        count = choose_local(source, slots, slots)
        print("Selected", count, flush=True)
        if count != 3:
            raise ValueError("Incomplete selection")
        output = render(*args, scratch=OUT, highlight=False, effects=True)
        print(build(output))


if __name__ == "__main__":
    asyncio.run(voice())
    with tempfile.TemporaryDirectory(dir=OUT) as tmp:
        asyncio.run(demo(Path(tmp).resolve()))
