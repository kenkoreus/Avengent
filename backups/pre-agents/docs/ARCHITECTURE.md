# Kiến trúc AVENGENT

[Hướng dẫn vận hành](../README.md) · [Checklist sprint](../ROADMAP.md) · [LangGraph](LANGGRAPH.md)

## Luồng xử lý

1. bot.py và python -m avengent cùng gọi avengent.app.main. Cấu hình được đọc khi khởi động.
2. Discord kiểm tra quyền, xác nhận tương tác và lưu công việc vào SQLite.
3. Worker nhận lease, lấy nguồn, soạn kịch bản và đánh giá từng vòng trong giới hạn ngân sách.
4. SQLite lưu phiên bản và thông báo chờ gửi. Discord gửi báo cáo cùng các nút duyệt. Khi yêu cầu sửa, giữ lại phiên bản cũ.
5. Quyết định duyệt gắn với trạng thái và phiên bản. Việc đăng video vẫn nằm ngoài luồng này.

## Chọn nơi sửa mã

| Trong avengent/ | Trách nhiệm |
| --- | --- |
| app.py, config.py, logging.py | Khởi động, cấu hình, nhật ký |
| domain.py | Trạng thái, ngoại lệ và dữ liệu chẩn đoán dùng chung |
| discord_bot/ | Client, lệnh, tương tác, nút duyệt và gửi thông báo |
| workflows/ | Pipeline hiện tại và đồ thị LangGraph tùy chọn |
| research/ | HTTP an toàn, trích xuất văn bản và quản lý nguồn |
| providers/ | Giao diện mô hình, xác minh billing và gọi Gemini |
| content/ | Xác thực kịch bản, chấm điểm, cải thiện và xuất báo cáo |
| persistence/ | Store, giao dịch, khôi phục và schema.sql |

Giữ xử lý nội dung độc lập với Discord. Khi thêm node LangGraph, dùng lại các dịch vụ hiện có và kiểm thử việc chạy lại sau gián đoạn. SQLite quản lý phiên bản, quota và outbox. Checkpoint không thay thế các giao dịch này.

## Phát triển trên Windows

Chạy từ thư mục chứa bot.py với Python 3.12. Khi đã tạo môi trường ảo, dùng PowerShell để kiểm thử ngoại tuyến và kiểm tra mã.

~~~powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -B -m unittest discover
.\.venv\Scripts\python.exe -B -m tests.test_pipeline
.\.venv\Scripts\ruff.exe check .
.\.venv\Scripts\ruff.exe format --check .
~~~

tests/ dùng dữ liệu tạm và dịch vụ giả lập. tools/check_gemini.py là công cụ thủ công có kết nối thật, kể cả khi chỉ xác minh billing. Xem README trước khi dùng.

## Dữ liệu và chuyển phiên bản

Giữ .env và SQLite ở thư mục dự án. DATABASE_PATH tương đối được tính từ thư mục chứa bot.py. Nếu từng chạy từ nơi khác, kiểm tra đường dẫn trước khi khởi động hoặc cấu hình đường dẫn tuyệt đối. Giữ schema.sql đi kèm store.py khi sao chép ứng dụng.

Dừng tiến trình cũ bằng Ctrl+C trước khi chạy bản mới. Bản sao pre-layout trong backups/ chỉ phục hồi mã và tài liệu. Sao lưu SQLite riêng bằng SQLite Backup API trước khi thay đổi schema. Không đưa bí mật, báo cáo nội bộ hoặc bản sao dữ liệu lên Git.
