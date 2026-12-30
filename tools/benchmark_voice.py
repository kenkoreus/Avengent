"""Offline benchmark with real ONNX inference and a mocked Discord transport."""

import argparse
import asyncio
import json
import tempfile
import time
import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

from core.config import ROOT
from integrations.discord.client import AgentBot
from services.tts.engine import generate_scenes
from tools.report_voice import summarize


async def main(compare=False):
    folder = ROOT / "data" / ("benchmark-" + uuid.uuid4().hex[:8])
    print(folder, flush=True)
    lines = Path(__file__).with_name("voice_sample.txt").read_text("utf-8-sig").splitlines()
    items = [dict(text=line, voice="Xuân Vĩnh") for line in lines if line.strip()]
    if compare:
        items = [
            dict(text=lines[0], voice=name)
            for name in ("Xu\u00e2n V\u0129nh", "Tr\u00fac Ly", "Th\u00e1i S\u01a1n", "Th\u1ee5c \u0110oan")
        ]
        await generate_scenes(items, folder)
        print(summarize(folder))
        for i, item in enumerate(items[:2], 1):
            cold = folder / f"reload-{i}"
            await generate_scenes([item], cold)
            print(summarize(cold))
        return
    with tempfile.TemporaryDirectory() as tmp:
        bot = AgentBot(1, 2, Path(tmp) / "benchmark.db")
        bot.store.setup()
        key = bot.store.create(2, "offline", "")
        cmd = bot.tree.get_command("status", guild=bot.guild)
        start = time.perf_counter()
        task = asyncio.create_task(generate_scenes(items, folder))
        lag = []
        latencies = []
        while not task.done():
            deadline = time.perf_counter() + 0.25
            await asyncio.sleep(0.25)
            lag.append((time.perf_counter() - deadline) * 1000)
            i = SimpleNamespace(
                client=bot,
                user=SimpleNamespace(id=2),
                guild_id=1,
                response=AsyncMock(),
                edit_original_response=AsyncMock(),
            )
            tick = time.perf_counter()
            await cmd.callback(i, key)
            latencies.append((time.perf_counter() - tick) * 1000)
            i.response.defer.assert_awaited_once()
            i.edit_original_response.assert_awaited_once()
        await task
        summary = dict(
            wall=time.perf_counter() - start,
            requests=len(lag),
            lag_max=max(lag),
            latency_max=max(latencies),
            latency_p95=sorted(latencies)[int(len(lag) * 0.95)],
        )
        (folder / "status.json").write_text(json.dumps(summary))
        print(summary)
        print(await asyncio.to_thread(summarize, folder))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--compare", action="store_true", help="Four preset voices and two fresh starts")
    asyncio.run(main(parser.parse_args().compare))
