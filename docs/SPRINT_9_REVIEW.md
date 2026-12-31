# Sprint 9 · Đánh giá bản dựng cục bộ

## Hai trang demo

Mở `reports/sprint9/index.html` để xem hoạt động của agent. Mở `reports/sprint9/admin.html` để chọn video và góp ý. Nút quay lại trên trang chi tiết dẫn về danh sách duyệt. Từ đó có thể quay lại tổng quan. Đây là các file cục bộ, không thực hiện đăng nhập hoặc ghi quyết định duyệt. Không đưa thư mục demo lên web công khai.

Chạy `python -B -m tools.demo_dashboard` để tạo trang người xem với logo gốc. Nếu đã có danh sách admin của Sprint 9, lệnh cập nhật các trang chi tiết liên kết từ danh sách đó. Video và danh sách demo cục bộ trong reports không nằm trong Git.

## Duyệt bản dựng

Mở `review.html` trong thư mục bản dựng, cạnh `video.mp4`. Có thể bấm vào mốc thời gian để xem cảnh. Chọn nhận xét cho từng cảnh và chọn Đúng, Báo nhầm hoặc Chưa rõ cho từng cảnh báo. Bấm **Xuất đánh giá (.json)** trước khi đóng tab. Ghi chú tự do được xuất riêng thành TXT. Trang này không gửi phản hồi lên máy chủ.

Để đối chiếu có hệ thống, chọn 3–5 video hoàn chỉnh khác nhau. Nên xem MP4 trước khi đọc gợi ý để giảm thiên lệch. Ghi nhận cả những lỗi chưa được AI báo. Thu phiếu của từng người với sự đồng ý của họ, lưu riêng theo người và phiên bản. Chạy lệnh sau từ thư mục gốc với đường dẫn thực tế.

```powershell
.\.venv\Scripts\python.exe -B -m tools.review_votes reports/sprint9/1362c26e76b0 .\votes-1362c26e76b0.json
```

Kết quả đếm nhận xét từng cảnh và phản hồi từng cảnh báo. `missed` là cảnh có lỗi bị bỏ sót theo người xem. `unsure` và `unrated` không được xem là đồng ý. Phiếu phải đúng phiên bản, mã lỗi, thứ tự và mốc thời gian. Không suy ra độ chính xác chỉ từ số cảnh báo hoặc một phiếu.

## Kiểm tra chuyển động trên video dài

Trong trang duyệt, nút **Xem chậm 0,5×** phát từ 0,8 giây trước cảnh báo đến 0,8 giây sau đoạn nghi vấn, sau đó tạm dừng và trả tốc độ về 1×. Có thể bấm **Trở về 1×** để tiếp tục ngay. Nút xuất hiện với cảnh báo chuyển động hoặc thứ tự thao tác. Phiếu đánh giá từng cảnh vẫn dùng được khi AI không phát hiện lỗi.

Bộ kiểm tra đọc chênh lệch độ sáng giữa các khung hình do FFmpeg đo. `stutter` đánh dấu nhiều lần hình gần như không thay đổi từ hai khung đến 0,25 giây, nằm giữa các khung chuyển động. `motion_pulse` đánh dấu nhiều đỉnh đột ngột lớn hơn năm lần mức trung vị lân cận. Cả hai yêu cầu ít nhất ba lần trong 1,5 giây. Bỏ qua mép cắt 0,18 giây, cảnh ngắn hơn một giây và video dưới 12 fps cho hai phép đo này. Hiệu ứng chớp sáng, stop motion và chuyển động theo nhịp có thể gây báo nhầm. Độ sáng không đo trực tiếp quỹ đạo camera hoặc chất lượng kể chuyện. Các tín hiệu này chỉ gợi ý kiểm tra.

Có thể đánh giá lại demo cũ chỉ có mốc lời thoại khi thư mục có thêm `edl.json` của AVENGENT. Công cụ ghép đoạn theo trung điểm và từ chối nếu phần đầu hoặc cuối cảnh lệch hơn một khung. Mã tư liệu kiểu `v0:16` và `p46` lần lượt đại diện cho video và ảnh. Bản gốc được giữ nguyên.

## Đánh giá lại video có sẵn

```powershell
.\.venv\Scripts\python.exe -B -m tools.audit_render reports/audit-new reports/demo-motion/1362c26e76b0
```

Lệnh nhận một hay nhiều thư mục AVENGENT gồm video, storyboard và quality.json. Thư mục đích của từng phiên bản phải chưa tồn tại. Dùng bản sao trên ổ đĩa, giữ nguyên dữ liệu gốc. Cần FFmpeg, FFprobe và tốc độ khung hình nguyên. Bản đánh giá này dùng lại điểm kỹ thuật và thông tin cảnh của lần dựng. Không gửi video ra ngoài hoặc tải model.

- `critic.json` giữ điểm kỹ thuật, chỉ số thẩm mỹ và nhận xét theo thời gian. Điểm hình dựa trên độ sáng, tương phản và chi tiết là chỉ báo kỹ thuật. Điểm LAION nếu có được ghi riêng.
- Mỗi lần kiểm tra chọn tối đa 12 shot có tư liệu trải đều, đọc khung ở 22%, 50%, 78%. CLIP đa ngôn ngữ so sánh với lời thoại và phần SRT đang hoạt động tại từng mốc, dùng lại khung hình đã lấy. Nếu không có bộ mã hóa đa ngôn ngữ thì có thể chỉ so sánh với từ khóa tiếng Anh. Xem `semantic_check`, `basis`, `frames_checked` và `caption_frames`. Đồ họa được kiểm tra riêng trên tối đa 12 đoạn, mỗi đoạn lấy 3 khung. CLIP đa ngôn ngữ đối chiếu trong nhóm đồ họa và không áp dụng điểm thẩm mỹ ảnh cho sơ đồ. Xem `graphics.semantic_check`, `graphics.frames_checked` và `graphics.caption_frames`. Khi thiếu model hoặc bộ suy luận đang bận, phần này có thể không chạy.
- Cảnh báo `caption_visual` cần ít nhất hai mẫu cùng hướng đến một shot khác, chênh lệch độ tương đồng trên 0,065. Đây là tín hiệu tương đối để xem lại. Không tự thay tư liệu chỉ vì cảnh báo này. Ngưỡng chưa được hiệu chỉnh bằng phiếu người xem.
- Phần SRT kiểm tra văn bản sau chuẩn hóa và mốc từng cảnh. Khoảng trống hoặc sai lệch trên 150 ms được đánh dấu. Không nhận dạng lại giọng trong video và không đọc chữ đã đốt vào hình. SRT thiếu hoặc lỗi được nêu riêng.

## Sửa và khôi phục

Luồng Assisted thử tối đa hai bản sửa cục bộ. Bản mới phải giảm cảnh báo, giữ độ phủ kiểm tra và đạt các giới hạn kỹ thuật, thẩm mỹ và nội dung. Điểm tương đồng lời thoại hoặc phụ đề từng shot không được giảm quá 0,035. Xem `repair.json` và `critic.json`. Khi không có lựa chọn đạt, giữ bản gốc. Các bản thử vẫn cần admin duyệt.

Để trở về bản gốc của một bản thử được chọn, admin dùng `/video` với `task_id`, `action:restore` và `revision` là mã bản thử đang chờ duyệt. Không dùng mã bản gốc. Chỉ chấp nhận khi storyboard vẫn khớp, chưa phê duyệt, không có giao dịch YouTube và luồng Assisted đang ở REVIEW. Bản gốc quay về trạng thái chờ duyệt và được đóng gói lại. Không xóa bản thử. Kiểm tra bằng preview trước khi quyết định. Nếu tiến trình dừng giữa lúc đổi con trỏ và ghi SQLite, thử lại cùng mã bản thử để hoàn tất.
