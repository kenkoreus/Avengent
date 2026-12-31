"""Offline synthetic bilingual retrieval check. No project data."""

from services.research.semantic import suggest

# Source, paraphrase, contradictory statement, expected warning, unrelated control.
CASES = (
    (
        "Solar panels generate electricity from sunlight.",
        "Tấm pin mặt trời biến ánh nắng thành điện.",
        "Pin mặt trời không tạo ra điện từ ánh sáng.",
        "phủ định",
        "Đầu bếp thái hành trước khi nấu.",
    ),
    (
        "The train stops at twelve stations on this route.",
        "Tuyến tàu này dừng tại mười hai ga.",
        "Tàu không dừng ở mười hai ga trên tuyến này.",
        "phủ định",
        "Bức tranh được vẽ bằng màu nước.",
    ),
    (
        "The museum opened its doors in 1984.",
        "Bảo tàng bắt đầu đón khách năm 1984.",
        "Bảo tàng mở cửa vào năm 1994.",
        "số liệu",
        "Cá voi giao tiếp bằng âm thanh.",
    ),
    (
        "Rice output increased by 15 percent.",
        "Sản lượng lúa tăng 15%.",
        "Sản lượng lúa giảm 15%.",
        "chiều thay đổi",
        "Trẻ học chơi đàn piano.",
    ),
    (
        "The telescope weighs 12 kilograms.",
        "Chiếc kính thiên văn nặng 12 kg.",
        "Kính thiên văn có khối lượng 20 kg.",
        "số liệu",
        "Cửa hàng bán bánh mì.",
    ),
    (
        "The app does not store passwords.",
        "Ứng dụng không lưu mật khẩu.",
        "Ứng dụng lưu lại mật khẩu.",
        "phủ định",
        "Người chạy bộ khởi động.",
    ),
    (
        "The number of library visitors fell by 8%.",
        "Số khách đến thư viện giảm 8%.",
        "Lượng người đến thư viện tăng 8%.",
        "chiều thay đổi",
        "Gió thổi qua đồi cát.",
    ),
    (
        "The orchestra has 60 musicians.",
        "Dàn nhạc gồm 60 nhạc công.",
        "Dàn nhạc có 40 nhạc công.",
        "số liệu",
        "Mưa lớn làm ngập đường.",
    ),
)


HOLDOUT = (
    (
        "The battery lasts for 18 hours.",
        "Thời lượng pin đạt 18 giờ.",
        "Pin dùng được 8 giờ.",
        "số liệu",
        "Bầy chim bay qua núi.",
    ),
    (
        "Visitors cannot swim in the lake.",
        "Du khách không được bơi trong hồ.",
        "Du khách được phép bơi trong hồ.",
        "phủ định",
        "Món súp cần thêm muối.",
    ),
    (
        "The bakery sold 300 loaves on Monday.",
        "Hôm thứ hai tiệm bán 300 ổ bánh mì.",
        "Tiệm bán 200 ổ bánh mì vào thứ hai.",
        "số liệu",
        "Máy tính đang cập nhật.",
    ),
    (
        "Wind power production rose by 25 percent.",
        "Sản lượng điện gió tăng 25 phần trăm.",
        "Sản lượng điện gió giảm 25%.",
        "chiều thay đổi",
        "Thợ thủ công đang dệt vải.",
    ),
)


def evaluate(scorer=None, cases=CASES):
    urls = [f"https://example.org/{i}" for i in range(len(cases))]
    claims = [dict(text=row[j], urls=urls) for row in cases for j in (1, 2, 4)]
    brief = dict(
        quality=dict(claims=claims),
        sources=[dict(url=url, status="OK", excerpt=row[0]) for url, row in zip(urls, cases)],
        facts=[dict(url=url, quote=row[0]) for url, row in zip(urls, cases)],
    )
    suggest(brief, scorer)
    if brief["quality"]["semantic_review"] != "RANKED":
        raise RuntimeError("Multilingual model unavailable or incomplete evaluation")
    counts = dict(top_match=0, wrong_source=0, missed=0, warnings=0, false_warning=0, unrelated_match=0)
    for i, row in enumerate(cases):
        same, opposite, control = claims[i * 3 : i * 3 + 3]
        for item in (same, opposite):
            key = (
                "top_match"
                if item.get("suggested_quote") == i + 1
                else "wrong_source"
                if "suggested_quote" in item
                else "missed"
            )
            counts[key] += 1
        counts["warnings"] += opposite.get("suggested_quote") == i + 1 and row[3] in opposite.get(
            "compare", []
        )
        counts["false_warning"] += bool(same.get("compare"))
        counts["unrelated_match"] += "suggested_quote" in control
    return counts


if __name__ == "__main__":
    print(evaluate())
    print("holdout", evaluate(cases=HOLDOUT))
