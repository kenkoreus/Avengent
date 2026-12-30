"""Offline smoke test in a disposable project. No Discord or Google clients."""

import asyncio
import json
import os
import shutil
import tempfile
from pathlib import Path
from types import SimpleNamespace

from agents.growth.seo import prepare
from agents.production.editor import render
from infrastructure.repositories import Store
from workflows.production_graph import render_voice_job
from workflows.visual_graph import visual_tick


async def demo(root, renderer=None):
    async def delivered(*args):
        return SimpleNamespace(id=1)

    store = Store(root / "demo.sqlite3")
    store.setup()
    key = store.create(1, "Trợ lý AI làm được gì?", "")
    script = dict(
        hook="Bạn muốn sắp xếp một chuyến đi?",
        thumbnail="Lên kế hoạch",
        scenes=[
            dict(
                narration="Trợ lý AI có thể gợi ý lịch trình. Bạn hãy kiểm tra giá vé trước khi đặt.",
                visual="Kiểm tra lịch trình và giá vé",
            )
        ],
    )
    store.submit(key, 1, json.dumps(script), 2)
    store.decide(key, 1, 1, "approve", voice=True)
    await render_voice_job(store, root, store.claim_voice(), renderer)
    store.decide_voice(key, 1, 1, "approve")
    for _ in range(2):
        await visual_tick(store, root, delivered)
    folder = await asyncio.to_thread(render, store, root, 1, key)
    await asyncio.to_thread(prepare, store.get(key), folder)
    return folder


if __name__ == "__main__":
    os.environ["HF_HUB_OFFLINE"] = "1"
    with tempfile.TemporaryDirectory() as tmp:
        output = asyncio.run(demo(Path(tmp)))
        target = Path("reports") / ("demo-" + output.name)
        target.mkdir(parents=True)
        for name in ("video.mp4", "voice.srt", "thumbnail.jpg", "probe.json", "youtube.json"):
            shutil.copy2(output / name, target / name)
        print(target)
