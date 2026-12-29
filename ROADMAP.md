# AVENGENT · Checklist phát triển

Đích đến là giao chủ đề qua Discord, kiểm soát từng bản duyệt và chỉ xuất bản khi quản trị viên xác nhận riêng. Dấu [x] ghi nhận phần đã triển khai. Xác nhận chạy thật và chuyển đổi production có mục riêng.

## Sprint 1 · Discord và dữ liệu
- [x] Lệnh tạo video, hàng đợi, trạng thái và nộp kịch bản thủ công
- [x] Giới hạn quyền theo máy chủ và quản trị viên
- [x] SQLite, lịch sử sự kiện và các phiên bản kịch bản bất biến
- [x] Nút duyệt, sửa, từ chối và kiểm tra phiên bản trong giao dịch
- [x] Hàng đợi gửi thông báo, thử lại có giới hạn tần suất và khôi phục sau restart

## Sprint 2 · Nghiên cứu và kịch bản
- [x] Nhận chủ đề, yêu cầu, URL, tài liệu, ngôn ngữ và thời lượng
- [x] Wikipedia, đọc URL công khai, chống SSRF, giới hạn kích thước và thời gian
- [x] Gemini qua HTTP bất đồng bộ, kiểm tra billing và ngân sách
- [x] JSON có cấu trúc, lưu nguồn và đối chiếu trích dẫn
- [x] Chạy nền, lease, tạm dừng an toàn và sửa theo phản hồi

## Sprint 2.5 · Kiểm soát chất lượng
- [x] Ước lượng thời lượng, kiểm tra nhịp đọc và cảnh báo ngôn ngữ
- [x] Rà soát số liệu, nguồn, thẻ lỗi thời và điểm cần xác minh
- [x] Phân cảnh theo shot, điểm biên tập và báo cáo Markdown
- [x] Lệnh /quality đọc phiên bản cũ không gọi Gemini

## Sprint 2.6 · Tự cải thiện
- [x] Dưới 80 điểm thì sửa chọn lọc tối đa hai vòng cho bản đầu
- [x] Chấm lại, dừng khi không tăng điểm hoặc hết ngân sách
- [x] Lưu bản nháp trung gian, chọn bản tốt nhất và gửi duyệt một lần

## Sprint 2.7 · Chuyển sang LangGraph
- [x] Rà soát mã, sao lưu mã nguồn và SQLite, chạy bộ test nền
- [x] Cài LangGraph và SQLite checkpointer tương thích Python 3.12
- [x] VideoState, StateGraph điều phối bằng quy tắc và đồ thị con nội dung
- [x] Tái sử dụng nghiên cứu, viết, kiểm tra chất lượng và tinh chỉnh
- [x] Gắn engine cố định theo task, duy trì tương thích dữ liệu cũ
- [x] Checkpoint riêng theo task, đối soát với SQLite nghiệp vụ
- [x] Dừng chờ duyệt và tiếp tục bằng interrupt, Command và Discord
- [x] Giữ billing guard, quota, lease, outbox và chống gọi lại khi chưa rõ kết quả
- [x] Test restart, lỗi checkpoint, đồng thời, hành vi hai engine và bản sao SQLite
- [x] Hướng dẫn bật thử, theo dõi và rollback
- [ ] Thử nghiệm Discord thật có kiểm soát, xác nhận trước khi đổi mặc định

## Sprint 2.7.1 · Tổ chức mã nguồn
- [x] Sao lưu mã, kiểm kê lệnh chạy và dữ liệu cần giữ nguyên
- [x] Tách Discord, điều phối, nội dung, nghiên cứu, Gemini và SQLite theo trách nhiệm
- [x] Tách bộ kiểm thử ngoại tuyến và công cụ gọi API thật
- [x] Giữ bot.py, .env, SQLite, checkpoint và cả hai engine tương thích
- [x] Cập nhật sơ đồ thư mục, hướng dẫn vận hành và kiểm tra hồi quy

### Cấu trúc theo vai trò agent
- [x] Tách core, agents, services, integrations, infrastructure và workflows ở gốc
- [x] Thêm main.py, tương thích bot.py và đường dẫn SQLite cũ
- [x] Chia tests thành unit, integration và e2e
- [x] Tạo khung production, growth và thư mục tài sản từng task
- [ ] Triển khai nghiệp vụ sản xuất và tăng trưởng theo từng sprint sau

## Sprint 2.8 · Nghiên cứu và bộ nhớ
- [x] Ưu tiên host khác nhau trong giới hạn URL tìm được
- [x] 2.8b · Thêm Crossref tùy chọn, giữ giới hạn 2 URL và báo lỗi từng nhà cung cấp
- [x] Ghi tín hiệu đánh giá nguồn và cảnh báo mâu thuẫn về số liệu, phủ định, xu hướng trong báo cáo
- [x] Cho phép admin chọn PROFILE và STYLE khi tạo video, đọc lại trước mỗi lần viết
- [ ] Xác định tính độc lập của nhà xuất bản, tác giả, độ tin cậy và ngày xuất bản
- [ ] Đối chiếu ngữ nghĩa sâu từng nhận định, kể cả diễn giải khác cấu trúc và khác ngôn ngữ
- [x] Bộ nhớ ghi chú SQLite giới hạn 200 mục, tìm chuỗi Unicode. Hoãn FTS5 đến khi cần mở rộng
- [x] Hồ sơ, phong cách, ghi chú admin cho task đã duyệt và cảnh báo trùng chủ đề đã lưu
- [x] Quyền xem, sửa, xóa bộ nhớ và giới hạn thời gian lưu

## Sprint 3 · Giọng đọc
- [ ] Kiểm tra CPU, GPU, RAM và giấy phép giọng tiếng Việt
- [ ] Chọn TTS cục bộ, tạo từng cảnh, chuẩn hóa và ghép âm thanh
- [ ] Đo thời lượng thật, đồng bộ timeline và thử nghe trên Discord
- [ ] Duyệt giọng đọc hoặc tạo lại từng phần

## Sprint 4 · Hình minh họa
- [ ] Tìm tài sản được phép dùng và lưu thông tin giấy phép
- [ ] Tạo ảnh cục bộ tùy chọn, chụp màn hình có kiểm soát
- [ ] Bố cục cảnh, đồ họa chuyển động và bộ nhớ đệm tài sản

## Sprint 5 · Dựng video
- [ ] FFmpeg, timeline, phụ đề tự động và chuyển cảnh
- [ ] Trộn âm thanh với nhạc có quyền sử dụng
- [ ] Render 1080p, kiểm tra bằng FFprobe và xem trước trên Discord
- [ ] Duyệt video hoàn chỉnh hoặc yêu cầu sửa

## Sprint 6 · YouTube
- [ ] OAuth tối thiểu quyền, thumbnail, SEO, mô tả và chương video
- [ ] Xác nhận trước khi tải lên riêng tư
- [ ] Lên lịch và yêu cầu xác nhận riêng trước khi công khai
- [ ] Chống tải trùng, lưu ID và nhật ký xuất bản

## Sprint 7 · Phân tích và cải thiện
- [ ] Lượt xem, CTR, thời gian xem và tỷ lệ giữ chân
- [ ] So sánh hiệu suất và đề xuất chủ đề
- [ ] Cập nhật bộ nhớ dài hạn sau khi quản trị viên duyệt

## Quy tắc xuyên suốt
- [ ] Mỗi sprint kiểm thử ngoại tuyến, xác nhận tương thích và cách quay lại phiên bản trước.
- [ ] Trước mỗi lần chạy thật kiểm tra quyền, ngân sách và điểm dừng cần người duyệt.
- [ ] Mỗi tích hợp mới phải có phương án không bắt buộc trả phí. Khóa bí mật không vào log, checkpoint hoặc kho mã.


