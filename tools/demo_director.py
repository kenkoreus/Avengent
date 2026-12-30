"""Six unrelated inputs in a disposable SQLite project. Never contacts Discord."""

import asyncio
import json
import tempfile
from pathlib import Path
from types import SimpleNamespace

from agents.production.editor import render
from infrastructure.repositories import Store
from workflows.production_graph import render_voice_job
from workflows.visual_graph import visual_tick

EXAMPLES = [
    ("Vì sao bầu trời có màu xanh?", "Ánh sáng và khí quyển"),
    ("Đầu tiên, trộn bột với nước. Sau đó, để bột nghỉ trước khi tạo hình.", "Bột bánh và nước"),
    ("Năm 1969 và năm 1989 là hai mốc khác nhau trong lịch sử mạng máy tính.", "Dòng thời gian"),
    ("Đi tàu so với đi xe khách, bạn muốn tiết kiệm thời gian hay chi phí.", "Hai lựa chọn"),
    ("Trong một bản nhạc, khoảng lặng cũng là một phần của nhịp điệu.", "[focus] Khoảng lặng"),
    ("Hãy nhìn kỹ đường gân trên chiếc lá, từ cuống đến tận mép lá.", "[detail] Gân lá"),
]


PACE_EXAMPLES = [
    (
        "Vì sao bầu trời có màu xanh? Hãy thử nhìn về phía chân trời. Màu xanh ở đó thường nhạt hơn màu ngay trên đầu bạn.",
        "[question] bầu trời :: Ánh sáng [graphic] | [contrast] chân trời :: Hai vùng sáng [graphic]",
    ),
    (
        "Đầu tiên, cho nước vào bột và trộn chậm. Khi không còn bột khô, hãy dừng lại một chút. Sau đó mới bắt đầu nhồi bột.",
        "[steps] trộn chậm :: Thao tác trộn [video: mixing flour water] | [detail] nhồi bột :: Bàn tay [video: kneading bread dough]",
    ),
    (
        "Năm 1969, những máy tính đầu tiên của mạng ARPANET được kết nối. Hai mươi năm sau, vào năm 1989, Tim đề xuất ý tưởng về web.",
        "[timeline] 1969 :: Các nút kết nối [graphic] | [timeline] 1989 :: Liên kết trang [graphic]",
    ),
    (
        "Đi tàu hay đi xe khách? Hãy so sánh thời gian từ cửa nhà đến điểm hẹn, kể cả lúc chờ và đổi chuyến.",
        "[question] đi xe khách :: Bến xe [photo: bus station] | [contrast] đổi chuyến :: Sơ đồ hành trình [graphic]",
    ),
    (
        "Hãy thử vỗ tay ba lần, rồi dừng lại. Khoảng lặng sau tiếng vỗ cuối cùng cũng góp phần tạo nên nhịp điệu.",
        "[focus] vỗ tay :: Hai tay [video: hands clapping] | [focus] khoảng lặng :: Nhịp điệu [graphic]",
    ),
    (
        "Nhìn kỹ chiếc lá dưới ánh sáng. Từ đường gân chính ở giữa, những đường gân nhỏ hơn tỏa dần về phía mép lá.",
        "[detail] chiếc lá :: Gân lá [photo: leaf veins] | [detail] tỏa dần :: Sơ đồ phân nhánh [graphic]",
    ),
]


async def demo(root, target, examples=EXAMPLES, *, renderer=None):
    async def delivered(*args):
        return SimpleNamespace(id=1)

    db = Store(root / "test.sqlite3")
    db.setup()
    key = db.create(1, "Sáu cách kể chuyện", "")
    body = dict(
        hook=examples[0][0],
        thumbnail=examples[0][1],
        scenes=[dict(narration=t, visual=v) for t, v in examples[1:]],
    )
    db.submit(key, 1, json.dumps(body, ensure_ascii=False), 2)
    db.decide(key, 1, 1, "approve", voice=True)
    await render_voice_job(db, root, db.claim_voice(), renderer)
    db.decide_voice(key, 1, 1, "approve")
    for _ in range(2):
        await visual_tick(db, root, delivered)
    folder = await asyncio.to_thread(render, db, root, 1, key, scratch=target)
    from tools.review_local import build

    build(folder)
    print(folder, flush=True)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--pacing", action="store_true")
    options = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        asyncio.run(
            demo(
                Path(tmp),
                Path("reports/demo-director").resolve(),
                PACE_EXAMPLES if options.pacing else EXAMPLES,
            )
        )
