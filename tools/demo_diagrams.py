"""Six text-free diagrams using the normal storyboard and render pipeline."""

import asyncio
import tempfile
from pathlib import Path

from tools.demo_director import demo

SCENES = [
    ("Các hành tinh chuyển động quanh một ngôi sao.", "Quỹ đạo hành tinh màu vàng"),
    ("Ở màng lọc, hạt nhỏ đi qua, còn hạt lớn bị giữ lại.", "Hạt đi từ trên xuống qua màng lọc"),
    ("Một giọt mực rơi vào nước, rồi dần lan ra khắp cốc.", "Mực khuếch tán trong nước"),
    ("Nhiều luồng dữ liệu cùng đổ về một điểm thu.", "Các luồng dữ liệu hội tụ từ trên xuống"),
    ("Từ một nguồn, tín hiệu được gửi tới nhiều nơi.", "Các nhánh tín hiệu phân kỳ màu cam"),
    ("Trên mặt hồ, từng vòng sóng lan xa dần.", "Gợn sóng trên mặt nước"),
]


async def paced(items, output_dir, *, checkpoint_dir):
    import wave

    from services.tts.engine import generate_scenes

    await generate_scenes(items, output_dir)
    for i, item in enumerate(items, 1):
        with (
            wave.open(str(Path(output_dir) / f"{i:03}.wav"), "rb") as src,
            wave.open(str(checkpoint_dir / f"{item['index']:03}.wav"), "wb") as dest,
        ):
            dest.setparams(src.getparams())
            silence = max(0.32, len(item["text"]) / 19 - src.getnframes() / src.getframerate())
            dest.writeframes(
                src.readframes(src.getnframes()) + bytes(round(silence * src.getframerate()) * 2)
            )


if __name__ == "__main__":
    out = Path("reports/demo-diagrams").resolve()
    out.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        asyncio.run(
            demo(Path(tmp), out, [(text, f"[focus] {cue} [graphic]") for text, cue in SCENES], renderer=paced)
        )
