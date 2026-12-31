"""Offline acceptance with separate development and final evaluation sets."""

import argparse
from pathlib import Path

from tools.benchmark_story import evaluate

CHALLENGE = [
    (
        "Bến phà tạm ngưng hoạt động vì gió mạnh.",
        "Gió lớn khiến các chuyến phà phải dừng lại.",
        "Gió lớn khiến các chuyến phà chạy chậm hơn.",
    ),
    (
        "Học sinh được mượn sách miễn phí tại thư viện.",
        "Các em có thể mang sách thư viện về đọc mà không mất tiền.",
        "Học sinh được đọc sách tại chỗ ở thư viện.",
    ),
    (
        "Cây cầu mới rút ngắn thời gian di chuyển giữa hai xã.",
        "Nhờ có cầu mới, đi từ xã này sang xã kia nhanh hơn.",
        "Cây cầu mới cho phép xe tải qua lại.",
    ),
    (
        "Cất điện thoại khi lái xe giúp hạn chế mất tập trung.",
        "Người lái dễ chú ý đến đường hơn khi đặt di động sang một bên.",
        "Cất điện thoại vào túi để tránh bị rơi.",
    ),
    (
        "Đất khô hạn làm năng suất lúa giảm.",
        "Ruộng thiếu nước khiến nông dân thu hoạch ít thóc hơn.",
        "Đất khô hạn làm chi phí tưới tiêu tăng.",
    ),
    (
        "Muốn đăng ký lớp học bạn phải điền đơn trực tuyến.",
        "Bạn cần hoàn tất biểu mẫu trên mạng để ghi danh khóa học.",
        "Bạn cần đóng học phí sau khi đăng ký lớp học.",
    ),
    (
        "Khách có thể đổi vé trước giờ khởi hành.",
        "Hành khách được phép thay vé khi xe chưa xuất bến.",
        "Khách có thể hoàn tiền trước giờ khởi hành.",
    ),
    (
        "Nhà ga bố trí lối đi riêng cho xe lăn.",
        "Người sử dụng xe lăn có đường đi dành riêng tại ga.",
        "Nhà ga có dịch vụ cho thuê xe lăn.",
    ),
    (
        "Buổi họp bắt đầu trễ vì mất điện.",
        "Sự cố cắt điện khiến cuộc họp khai mạc muộn.",
        "Buổi họp kết thúc sớm vì mất điện.",
    ),
    (
        "Phòng thu sử dụng vật liệu cách âm để chặn tiếng ồn bên ngoài.",
        "Âm thanh từ bên ngoài khó lọt vào phòng thu nhờ lớp vật liệu chống ồn.",
        "Phòng thu dùng tấm tiêu âm để giảm tiếng vang bên trong.",
    ),
    (
        "Phim có phụ đề tiếng Việt cho khán giả trong nước.",
        "Người xem tại Việt Nam có thể đọc lời thoại dịch sang tiếng Việt ở dưới màn hình.",
        "Phim được lồng tiếng Việt cho khán giả trong nước.",
    ),
    (
        "Nhân viên được tự chọn giờ bắt đầu làm việc.",
        "Công ty cho phép người lao động quyết định thời điểm vào ca.",
        "Nhân viên được chọn địa điểm làm việc.",
    ),
    (
        "Máy tự tắt sau khi quá nóng.",
        "Khi nhiệt độ vượt ngưỡng, thiết bị tự ngừng hoạt động.",
        "Máy phát âm thanh cảnh báo khi quá nóng.",
    ),
    (
        "Bảo tàng cấm khách chụp ảnh trong phòng trưng bày.",
        "Du khách không được phép dùng máy ảnh bên trong khu triển lãm.",
        "Bảo tàng cấm khách chạm vào hiện vật.",
    ),
    (
        "Hãng vận chuyển giao hàng tận nhà cho khách.",
        "Bưu kiện được đơn vị giao nhận mang đến tận nơi ở của người mua.",
        "Khách phải tới điểm giao nhận để lấy hàng.",
    ),
    (
        "Tàu cao tốc nối hai thành phố ven biển.",
        "Hai đô thị bên bờ biển được kết nối bằng tuyến đường sắt tốc độ cao.",
        "Tàu cao tốc dừng ở một ga ven biển.",
    ),
    (
        "Nước sông dâng cao khiến dân cư phải sơ tán.",
        "Người dân buộc phải rời nhà vì mực nước sông lên cao.",
        "Nước sông dâng cao làm hư hỏng nhiều hoa màu.",
    ),
    (
        "Cửa kính giúp ánh sáng tự nhiên đi vào phòng.",
        "Nắng ngoài trời chiếu được vào căn phòng qua lớp kính.",
        "Cửa kính giúp giảm tiếng ồn từ đường phố.",
    ),
    (
        "Chiếc đồng hồ này đo được nhịp tim.",
        "Thiết bị đeo tay này có thể đếm số lần tim đập mỗi phút.",
        "Chiếc đồng hồ này đếm bước chân khi đi bộ.",
    ),
    (
        "Hành lý quá cân sẽ bị tính thêm phí.",
        "Khách phải trả thêm tiền nếu vali nặng hơn mức cho phép.",
        "Hành lý quá khổ phải gửi ở quầy riêng.",
    ),
]


FINAL = [
    (
        "Chiếc máy bơm này hoạt động nhờ năng lượng mặt trời.",
        "Ánh nắng cung cấp năng lượng để vận hành máy bơm.",
        "Chiếc máy bơm này đưa nước lên mái nhà.",
    ),
    (
        "Khách phải xuất trình hộ chiếu khi nhận phòng.",
        "Lúc làm thủ tục vào ở, du khách cần đưa hộ chiếu cho lễ tân.",
        "Khách phải thanh toán tiền cọc khi nhận phòng.",
    ),
    (
        "Bảo dưỡng xe định kỳ giúp kéo dài tuổi thọ động cơ.",
        "Động cơ bền hơn nếu bạn chăm sóc xe theo lịch.",
        "Bảo dưỡng xe định kỳ giúp phát hiện lỗi phanh.",
    ),
    (
        "Buổi biểu diễn được chuyển sang tháng sau.",
        "Đêm diễn sẽ diễn ra vào tháng tới thay vì lịch cũ.",
        "Buổi biểu diễn được chuyển sang địa điểm khác.",
    ),
    (
        "Cả khu phố mất điện sau trận giông.",
        "Cơn giông đi qua làm nguồn điện toàn khu bị gián đoạn.",
        "Cả khu phố mất nước sau trận giông.",
    ),
    (
        "Trẻ em vào công viên không phải mua vé.",
        "Công viên miễn phí vé vào cửa cho các em nhỏ.",
        "Trẻ em vào công viên phải có người lớn đi cùng.",
    ),
    (
        "Xe buýt chỉ dừng tại những điểm quy định.",
        "Tài xế xe buýt chỉ được đón trả khách ở các trạm chính thức.",
        "Xe buýt chỉ chạy vào giờ cao điểm.",
    ),
    (
        "Đầu bếp dùng mật ong thay cho đường.",
        "Để tạo vị ngọt, người nấu đổi từ đường sang mật ong.",
        "Đầu bếp dùng mật ong để tạo màu cho bánh.",
    ),
    (
        "Đóng các ứng dụng chạy nền giúp pin dùng lâu hơn.",
        "Điện thoại sẽ lâu hết pin hơn nếu tắt những chương trình chạy ngầm.",
        "Đóng các ứng dụng chạy nền giúp giải phóng bộ nhớ.",
    ),
    (
        "Đoàn tàu rời ga sớm hơn dự kiến.",
        "Chuyến tàu đã xuất phát trước thời điểm trong kế hoạch.",
        "Đoàn tàu đến ga sớm hơn dự kiến.",
    ),
    (
        "Nhiều loài chim di cư để tránh rét.",
        "Khi trời trở lạnh, nhiều loài chim tìm đến vùng ấm áp hơn.",
        "Nhiều loài chim di cư để tìm nơi sinh sản.",
    ),
    (
        "Gửi thư điện tử nhanh hơn gửi thư giấy.",
        "So với bưu tín truyền thống, email đến tay người nhận sớm hơn.",
        "Gửi thư điện tử rẻ hơn gửi thư giấy.",
    ),
    (
        "Nhà máy dùng lại nước sau khi xử lý.",
        "Nước thải đã qua xử lý được đưa trở lại sử dụng trong xưởng.",
        "Nhà máy xả nước ra sông sau khi xử lý.",
    ),
    (
        "Thư viện kéo dài giờ mở cửa trong mùa thi.",
        "Đến kỳ thi, bạn đọc có thể ở lại thư viện lâu hơn thường lệ.",
        "Thư viện tăng số chỗ ngồi trong mùa thi.",
    ),
    (
        "Vận động viên bỏ cuộc vì chấn thương.",
        "Chấn thương khiến tuyển thủ phải dừng thi đấu giữa chừng.",
        "Vận động viên nghỉ tập để tránh chấn thương.",
    ),
    (
        "Hồ sơ cần có chữ ký của phụ huynh.",
        "Cha mẹ phải ký tên vào bộ giấy tờ này.",
        "Hồ sơ cần có ảnh của học sinh.",
    ),
    (
        "Cơn bão khiến nhiều chuyến bay bị hủy.",
        "Do bão, hàng loạt chuyến bay đã bị đình chỉ.",
        "Cơn bão khiến nhiều chuyến bay đổi hướng.",
    ),
    (
        "Mật độ xe cao làm thời gian di chuyển tăng lên.",
        "Đường đông xe khiến hành trình kéo dài hơn.",
        "Mật độ xe cao làm tiếng ồn tăng lên.",
    ),
    (
        "Chủ nhà đã thay toàn bộ cửa sổ cũ.",
        "Tất cả cửa sổ trước đây đều được gia chủ đổi sang loại mới.",
        "Chủ nhà đã sơn lại toàn bộ cửa sổ cũ.",
    ),
    (
        "Hệ thống tự gửi thông báo khi đơn hàng được giao.",
        "Ngay khi hàng tới người nhận, phần mềm tự động phát đi tin báo.",
        "Hệ thống tự gửi thông báo khi đơn hàng được xác nhận.",
    ),
]


def gate(results):
    hits = sum(r["matches"] for r in results)
    total = hits + sum(r["misses"] for r in results)
    errors = sum(r["false_controls"] + len(r["other_pairs"]) for r in results)
    passed = total >= 20 and 100 * hits >= 95 * total and 100 * hits >= 95 * (hits + errors)
    return dict(hits=hits, total=total, errors=errors, passed=passed)


def run():
    parser = argparse.ArgumentParser()
    parser.add_argument("--report", action="store_true")
    parser.add_argument("--nli", action="store_true")
    parser.add_argument("--development", action="store_true")
    args = parser.parse_args()
    cases = CHALLENGE if args.development else FINAL
    from agents.content.idea_nli import rerank

    lines = []
    results = []
    for i in range(0, len(cases), 5):
        lines.append(f"## Nhóm {i // 5 + 1}")
        results.append(evaluate(cases[i : i + 5], lines=lines, reviewer=rerank if args.nli else None))
    result = gate(results)
    print(result)
    if args.report:
        path = Path(__file__).resolve().parents[1] / "reports/sprint11/acceptance.md"
        if args.nli:
            path = path.with_name("acceptance-nli.md")
        if args.development:
            path = path.with_stem(path.stem + "-dev")
        path.parent.mkdir(exist_ok=True, parents=True)
        summary = (
            f"Phát hiện {result['hits']}/{result['total']} cặp. Cảnh báo sai {result['errors']}. Kết quả "
            + ("ĐẠT" if result["passed"] else "CHƯA ĐẠT")
        )
        path.write_text("\n".join(["# Kiểm tra lặp ý · 20 nhóm giả lập", summary, "", *lines]), "utf8")
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(run())
