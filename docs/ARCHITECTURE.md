# AVENGENT · Cấu trúc theo vai trò agent

[Hướng dẫn](../README.md) · [Sprint](../ROADMAP.md) · [LangGraph](LANGGRAPH.md)

Từ thư mục gốc, chạy main.py bằng Python 3.12. Hai cách chạy cũ bot.py và python -m avengent cùng gọi main.main. Chỉ chạy một tiến trình bot.

| Thư mục | Trách nhiệm |
| --- | --- |
| core/ | Cấu hình, trạng thái, ngoại lệ, định tuyến, checkpoint và đồ thị cha LangGraph |
| agents/content/ | researcher thu thập nguồn, writer soạn brief, fact_checker đối chiếu URL và trích dẫn, critic chấm điểm, refiner lập kế hoạch sửa |
| services/ | llm cung cấp Gemini, billing bảo vệ chi phí, research lấy và xử lý dữ liệu công khai |
| integrations/discord/ | Lệnh, xác thực admin, nút duyệt và gửi báo cáo |
| infrastructure/ | database quản lý kết nối và schema.sql, repositories quản lý giao dịch, outbox quản lý gửi lại, worker thực thi công việc |
| workflows/content_graph.py | Đồ thị con điều phối các bước nội dung khi dùng LangGraph |
| tests/ | unit, integration và e2e. Dịch vụ bên ngoài được giả lập |
| tools/ | Công cụ gọi dịch vụ thật theo yêu cầu |

Discord tạo task và lưu vào SQLite. Worker nhận lease rồi chạy engine đã lưu cho task. Cả hai engine dùng chung kiểm tra billing, quota và phiên bản. Writer gọi fact_checker trong lúc kiểm tra kết quả. Khớp trích dẫn chưa đủ để kết luận lời thoại chính xác. Quyết định duyệt cần đúng phiên bản.

Sau khi duyệt kịch bản, voice_jobs lưu phiên bản và quyền xử lý. production_graph chạy Voice Agent và ghép WAV theo timeline. Discord gửi bản nghe thử để admin quyết định. Video và xuất bản thuộc các sprint sau.

## Dữ liệu

- .env ở cạnh main.py. DATABASE_PATH được ưu tiên, đường dẫn tương đối tính từ thư mục gốc.
- Nếu chưa cấu hình, ưu tiên avengent.sqlite3 cũ ở gốc. Cài mới dùng data/avengent.sqlite3. Checkpoint chỉ được tạo khi dùng LangGraph. Giữ cả thư mục data/ khi sao chép mã.
- Khi tạo task qua Discord, bot chuẩn bị data/projects/AVG-XXXXXXXX/ với research, scripts, audio, visuals, subtitles, renders và thumbnails. SQLite vẫn lưu nguồn và phiên bản. Không tự xuất nội dung nhạy cảm ra tệp.
- Dừng bot bằng Ctrl+C trước khi đổi phiên bản. backups/pre-agents/ chỉ là bản sao mã và tài liệu. Sao lưu SQLite riêng bằng SQLite Backup API.

## Kiểm tra ngoại tuyến

~~~powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -B -m unittest discover
.\.venv\Scripts\python.exe -B -m tests.e2e.test_pipeline
.\.venv\Scripts\ruff.exe check .
.\.venv\Scripts\ruff.exe format --check .
~~~
