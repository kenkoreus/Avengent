"""Synthetic Vietnamese pairs. Each row contains a paraphrase and a topical distractor."""

CASES = [
    (
        "Hành khách phải mua vé trước khi lên tàu.",
        "Muốn đi xe lửa, bạn cần trả tiền lấy chỗ từ trước.",
        "Hành khách nên kiểm tra số ghế trước khi lên tàu.",
    ),
    (
        "Trời mưa lớn khiến nhiều tuyến phố bị ngập.",
        "Sau trận mưa như trút nước, hàng loạt con đường chìm trong biển nước.",
        "Trời mưa lớn khiến nhiều tuyến phố kẹt xe.",
    ),
    (
        "Hãy sao lưu dữ liệu trước khi cài đặt lại máy tính.",
        "Để tránh mất tệp, nhớ tạo bản dự phòng rồi mới cài lại hệ thống.",
        "Hãy sao lưu dữ liệu lên một ổ đĩa ngoài.",
    ),
    (
        "Cây cần ánh sáng mặt trời để tạo ra thức ăn.",
        "Nhờ nắng, thực vật tự sản xuất chất dinh dưỡng.",
        "Cây cần nước để vận chuyển chất dinh dưỡng.",
    ),
    (
        "Tiệm bánh đã bán hết hàng trước giờ trưa.",
        "Chưa đến mười hai giờ mà chẳng còn chiếc bánh nào trên kệ.",
        "Tiệm bánh đã mở cửa từ sáng sớm.",
    ),
    (
        "Chiếc xe này chạy hoàn toàn bằng điện.",
        "Động cơ của ô tô chỉ lấy năng lượng từ pin.",
        "Chiếc xe điện này có thể sạc tại nhà.",
    ),
    (
        "Đọc sách mỗi ngày giúp mở rộng vốn từ.",
        "Duy trì thói quen đọc thường xuyên giúp bạn biết thêm nhiều từ mới.",
        "Đọc sách mỗi ngày giúp giảm căng thẳng.",
    ),
    (
        "Buổi hòa nhạc phải hủy vì thời tiết xấu.",
        "Ban tổ chức đành bỏ đêm diễn do trời mưa bão.",
        "Buổi hòa nhạc phải chuyển vào trong nhà vì thời tiết xấu.",
    ),
]

HOLDOUT = [
    (
        "Lũ trẻ đang ngủ nên xin hãy giữ yên lặng.",
        "Đừng làm ồn kẻo đánh thức các em bé.",
        "Nhà có trẻ nhỏ nên cần che chắn ổ điện.",
    ),
    (
        "Giá vé đã bao gồm bữa ăn sáng.",
        "Du khách được dùng điểm tâm mà chẳng phải trả thêm tiền.",
        "Khách sạn phục vụ món ăn địa phương vào buổi sáng.",
    ),
    (
        "Đường trơn khiến tài xế mất lái.",
        "Mặt đường quá trơn làm người điều khiển xe không còn kiểm soát được vô lăng.",
        "Trời có tuyết nên xe cần lắp lốp mùa đông.",
    ),
    (
        "Thức khuya thường xuyên làm bạn khó tập trung.",
        "Việc ngủ muộn liên tục khiến khả năng chú ý suy giảm.",
        "Thiếu ngủ kéo dài dễ làm cơ thể mệt mỏi.",
    ),
    (
        "Nông dân tưới ruộng lúc bình minh.",
        "Khi mặt trời vừa mọc, người trồng lúa dẫn nước vào đồng.",
        "Cuối vụ, bà con thu hoạch thóc rồi đem phơi.",
    ),
    (
        "Mật khẩu phải được giữ bí mật.",
        "Hãy bảo vệ mã đăng nhập của bạn khỏi người khác.",
        "Tài khoản cho phép xác thực bằng vân tay.",
    ),
]


def evaluate(cases, *, lines=None, reviewer=None):
    from agents.content.idea_review import review_ideas
    from agents.content.story import idea_pairs

    claims = [dict(scene=i + 1, text=t) for i, t in enumerate(t for row in cases for t in row)]
    q = dict(claims=claims, idea_pairs=list(idea_pairs(claims)))
    (reviewer or review_ideas)(q)
    if q["idea_review"] != "CHECKED":
        raise RuntimeError(q["idea_review"])
    found = {(p["first"], p["second"]) for p in q["idea_pairs"]}
    correct = {(i, i + 1) for i in range(1, len(claims), 3)}
    controls = {(i, i + 2) for i in range(1, len(claims), 3)}
    if lines is not None:
        for i, (first, second, control) in enumerate(cases):
            start = 3 * i + 1
            label = "Phát hiện" if (start, start + 1) in found else "Bỏ sót"
            warning = "Cảnh báo nhầm" if (start, start + 2) in found else "Không cảnh báo"
            lines.extend(
                [
                    f"### {i + 1} · {label}",
                    "",
                    f"- Câu gốc · {first}",
                    f"- Diễn đạt lại · {second}",
                    f"- Đối chứng · {control} ({warning})",
                    "",
                ]
            )
        lines.append(f"Cặp khác cần xem · {sorted(found - correct - controls)}")
    return dict(
        matches=len(correct & found),
        misses=len(correct - found),
        false_controls=len(controls & found),
        other_pairs=sorted(found - correct - controls),
    )


EXTRA = [
    (
        "Cửa hàng đóng cửa vào chủ nhật.",
        "Ngày cuối tuần này tiệm sẽ nghỉ bán vào ngày chủ nhật.",
        "Khách ghé mua hàng từ sáng thứ hai.",
    ),
    (
        "Rừng bị chặt phá khiến động vật mất nơi sinh sống.",
        "Việc đốn cây hàng loạt tước đi mái nhà của nhiều loài thú.",
        "Lâm tặc vận chuyển gỗ bằng đường sông.",
    ),
    (
        "Máy bay cất cánh muộn do sương mù.",
        "Tầm nhìn kém vì màn sương dày khiến chuyến bay bị trì hoãn.",
        "Hành khách đang chờ lấy hành lý ở sân bay.",
    ),
    (
        "Vận động thường xuyên có lợi cho tim mạch.",
        "Trái tim khỏe hơn nếu bạn duy trì tập thể dục đều đặn.",
        "Chạy bộ giúp kiểm soát cân nặng.",
    ),
    (
        "Dân làng phải rời nhà để tránh bão.",
        "Cơn cuồng phong buộc cư dân địa phương sơ tán.",
        "Gió giật làm tốc mái nhiều ngôi nhà.",
    ),
    (
        "Công ty cho phép nhân viên làm việc tại nhà.",
        "Người lao động có thể hoàn thành công việc từ xa mà không cần đến văn phòng.",
        "Doanh nghiệp đang tuyển thêm nhân sự.",
    ),
]
FRESH = [
    (
        "Giấy có thể tái chế để tiết kiệm gỗ.",
        "Tận dụng lại giấy cũ giúp giảm số cây phải đốn.",
        "Thu gom giấy riêng giúp phân loại rác thuận tiện.",
    ),
    (
        "Quán chỉ nhận thanh toán bằng tiền mặt.",
        "Khách tới đây phải trả bằng tiền giấy hoặc tiền xu.",
        "Quán chỉ phục vụ đồ uống mang đi.",
    ),
    (
        "Nhiệt độ thấp giúp thức ăn lâu hỏng hơn.",
        "Bảo quản lạnh kéo dài thời gian sử dụng thực phẩm.",
        "Thức ăn nóng cần để nguội trước khi cất.",
    ),
    (
        "Cầu bị đóng để sửa chữa vào ban đêm.",
        "Mỗi tối phương tiện phải tránh cây cầu đang được tu bổ.",
        "Cầu có lối đi riêng cho khách bộ hành.",
    ),
    (
        "Đội chủ nhà giành chiến thắng trong trận chung kết.",
        "Cúp vô địch đã thuộc về các cầu thủ thi đấu trên sân nhà.",
        "Khán giả cổ vũ đội nhà suốt trận chung kết.",
    ),
    (
        "Khói bụi làm giảm tầm nhìn của người lái xe.",
        "Tài xế khó nhìn rõ đường vì màn bụi dày đặc.",
        "Lái xe trong bụi mịn có thể ảnh hưởng sức khỏe.",
    ),
    (
        "Trồng cây trên mái nhà giúp hạ nhiệt bên trong.",
        "Vườn trên sân thượng giữ cho không gian sống mát hơn.",
        "Trồng rau trên mái cần có hệ thống thoát nước.",
    ),
    (
        "Học viên được cấp chứng chỉ sau khi hoàn thành khóa học.",
        "Kết thúc chương trình đào tạo, người tham dự sẽ nhận giấy chứng nhận.",
        "Học viên phải nộp bài tập vào cuối tuần.",
    ),
]


if __name__ == "__main__":
    import argparse
    from pathlib import Path

    parser = argparse.ArgumentParser()
    parser.add_argument("--report", action="store_true")
    args = parser.parse_args()
    lines = [
        "# Kiểm tra lặp ý trên câu mẫu",
        "",
        "Mỗi nhóm chạy riêng. Ba nhóm đầu dùng khi chọn ngưỡng. Nhóm cuối dùng để đánh giá sau khi chọn ngưỡng. Các câu là ví dụ giả lập.",
        "",
    ]
    for number, group in enumerate((CASES, HOLDOUT, EXTRA, FRESH), 1):
        section = []
        result = evaluate(group, lines=section)
        print(result)
        lines.extend([f"## Nhóm {number} · phát hiện {result['matches']}/{len(group)} cặp", "", *section, ""])
    if args.report:
        target = Path(__file__).resolve().parents[1] / "reports/sprint11/idea-benchmark.md"
        target.parent.mkdir(exist_ok=True, parents=True)
        target.write_text("\n".join(lines), encoding="utf8")
