# AVENGENT · Kiểm thử trên máy chủ

Mục tiêu là chạy toàn bộ production trên cloud. Chưa có nhà cung cấp hoặc gói trả phí nào được chọn. Bản này chuẩn bị kiểm thử trên một máy Linux, SQLite và thư mục dự án nằm trên ổ đĩa bền vững của máy đó. Không dùng nhiều máy ghi vào SQLite qua mạng.

## Ổ lưu trữ và thử nghiệm offline

Để trống `PROJECTS_PATH` để giữ `data/projects`. Muốn dùng ổ bền vững, dừng cả bot và worker, sao lưu trước khi đổi cấu hình. Phục hồi vào thư mục mới, trỏ `PROJECTS_PATH` tới đường dẫn tuyệt đối của thư mục `projects` đã phục hồi, ví dụ `/srv/avengent/projects`. Đặt `DATABASE_PATH` tương ứng cho cả hai tiến trình. Chỉ dùng thư mục riêng của ứng dụng, nằm trên ổ đã mount, có quyền đọc và ghi, không chứa khóa hay dữ liệu khác. Cấu hình không tự di chuyển file hoặc xác nhận mount. Kiểm tra mount trước khi khởi động. Backup dùng cùng cấu hình và sao chép toàn bộ thư mục này.

Sau khi cài Python, dependencies và FFmpeg, chạy `python -B -m tools.host_smoke` trong venv. Lệnh dùng thư mục tạm, dựng 2 giây 640×360 với phụ đề và âm thử, kiểm tra H.264/AAC, 60 khung hình, sao lưu và phục hồi SQLite cùng file. Chạy thêm `python -B -m unittest tests.integration.test_external_worker` để thử worker riêng. Kết quả clip ngắn chưa đủ để chọn cấu hình máy chủ.

## Thử trên Linux x86-64

Dùng tài khoản riêng, môi trường phát triển tách biệt, Python 3.12 kèm venv, FFmpeg và FFprobe trên PATH, font DejaVu Sans thường và đậm. Kiểm tra CPU hỗ trợ AVX2 trước khi dùng model đa ngôn ngữ hiện tại. Chưa xác minh ARM. Trên Ubuntu 24.04 các gói hệ thống tương ứng là `python3.12-venv`, `ffmpeg`, `fonts-dejavu-core`. Chạy từ thư mục gốc repo. Cài thư viện cần Internet.

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -B -m unittest discover
```

Muốn thử media thật, chạy khối sau trên máy được phép tải model. Setup tạo môi trường và tải model, không kết nối Discord. Dùng cấu hình thử riêng, giữ AI tắt nếu chưa xác minh được billing. Doctor cần cấu hình bot hợp lệ để qua bước kiểm tra cấu hình. Không dùng token production khi thử. Với Linux, khi cần Gemini, chỉ định đường dẫn tuyệt đối tới tệp ADC được cấp riêng bằng `GOOGLE_APPLICATION_CREDENTIALS` bên ngoài repository. Giữ nguyên chính sách billing.

```bash
.venv/bin/python -B -m tools.operations setup
.venv/bin/python -B -m tools.operations doctor
.venv/bin/python -B -m tools.operations start --check-only
.venv/bin/python -B -m tools.demo_director
```

Ghi lại CPU, RAM đỉnh, dung lượng tạm và thời gian dựng trên máy đích. Kiểm tra phụ đề tiếng Việt, âm thanh, CLIP và Whisper. Demo sử dụng lời mẫu và SQLite tạm. Chạy thử video đủ dài trước khi chọn cấu hình. Chưa có kết quả đo Linux hoặc cloud.

## Sao lưu và diễn tập khôi phục

Dừng tất cả bot và worker, kể cả các tiến trình khởi chạy trực tiếp qua main.py. Khóa của công cụ chỉ phối hợp với launcher trong cùng thư mục trên một máy. Hai database và thư mục media được sao chép lần lượt. Không chạy khi còn tác vụ ghi dữ liệu.

Dùng đường dẫn database thực tế. Ví dụ dưới áp dụng cho cài mới, nếu dùng database cũ ở gốc hoặc DATABASE_PATH riêng thì thay đối số đầu tiên. Chọn thư mục cha riêng tư ngoài repository, đủ chỗ và có quyền ghi. Hai thư mục đích chưa được tồn tại. Trên Windows thay `.venv/bin/python` bằng `.venv\Scripts\python.exe`.

```bash
.venv/bin/python -B -m tools.snapshot backup data/avengent.sqlite3 ../avengent-backup-001
.venv/bin/python -B -m tools.snapshot restore ../avengent-backup-001 ../avengent-restore-001
```

- Backup dùng SQLite Backup API và quick_check, lấy checkpoint nếu có và toàn bộ thư mục project đã cấu hình. Không sao chép thư mục credentials, .env ở gốc, model hoặc reports. Giữ bí mật ngoài thư mục dự án media. Bản sao chứa nội dung riêng tư, chưa mã hóa. Cần lưu bản mã hóa riêng ngoài máy production.
- Chỉ dùng bản sao tin cậy. File snapshot.json chứa SHA-256 để phát hiện lỗi sao chép, không xác thực người tạo. Nếu lệnh báo lỗi, không sử dụng đích dở dang.
- Restore tạo bộ dữ liệu riêng, không chuyển bot sang bản mới. Thư mục kết quả có avengent.sqlite3, projects và checkpoint nếu có. Khi khôi phục ngoài data mặc định, tên checkpoint dùng hậu tố .checkpoints.sqlite3 của database chính.
- Đối chiếu số task, script_versions, approval_outbox, calls, phiên bản và media với bản gốc khi bot vẫn dừng. Nghiệm thu bằng bản sao tách biệt, khóa truy cập dịch vụ thật để tránh gửi lại thông báo hoặc upload. Giữ nguyên dữ liệu cũ để quay lại nếu kiểm tra thất bại.
- Khi chuyển máy, khôi phục vào thư mục mới, kiểm tra PROJECTS_PATH (mặc định data/projects) và kiểm tra DATABASE_PATH cùng core.checkpoints.checkpoint_path trước khi bật bot. Không chạy song song hai bản có cùng dữ liệu hoặc token.

## Điều kiện trước khi cho phép production

Kiểm tra tắt máy phát triển, khởi động lại worker giữa job, không tạo phiên bản trùng, khôi phục backup trên máy cloud khác và xác minh khả năng duyệt khi mất mạng. Tách quyền truy cập theo agent và kênh ở từng giao diện. Không mở public thư mục dự án. Thử xuất bản bằng mock cho tới khi admin cho phép riêng.
