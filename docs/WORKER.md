# Chạy worker riêng cho AVENGENT

Mặc định `WORKER_MODE=embedded` chạy bot và xử lý nền trong cùng tiến trình. Chỉ bật `external` khi có thể vận hành hai tiến trình trên **cùng máy**, dùng chung SQLite và [thư mục project](CLOUD_READINESS.md) qua `PROJECTS_PATH` (mặc định `data/projects`). Máy này có thể là máy chủ sau khi kiểm thử môi trường đích. Chưa hỗ trợ nhiều máy cùng ghi SQLite.

## Kiểm tra từ thư mục gốc

```powershell
.\.venv\Scripts\python.exe -B -m tools.worker list
.\.venv\Scripts\python.exe -B -m tools.worker check
```

`list` liệt kê mọi năng lực đã đăng ký. `check` đọc cấu hình, báo chế độ, các bước đang bật và sự tồn tại của tệp DB. Hai lệnh này không nhận job hay xác minh kết nối nhà cung cấp. Khi tắt AI, `sync-review` thay cho `content`.

## Chuyển chế độ

1. Đợi công việc hiện tại xong rồi dừng bot bằng Ctrl+C. Đặt `WORKER_MODE=external` trong `.env`. Kiểm tra cả biến môi trường hệ thống vì chúng được ưu tiên. Chạy lại `check`.
2. Trong cửa sổ thứ nhất chạy `.\.venv\Scripts\python.exe main.py`. Đợi Discord báo `ready` để bảo đảm DB và thư mục dự án đã được khởi tạo.
3. Trong cửa sổ thứ hai chạy `.\.venv\Scripts\python.exe -B -m tools.worker run --agent youtube-channel`. Lệnh này có thể xử lý ngay các job thật đang chờ. `once` thay cho `run` cũng xử lý thật, chỉ chạy một lượt và không chạy song song với `run`.
4. Để quay lại, dừng cả hai tiến trình, đợi worker thoát rồi đặt `WORKER_MODE=embedded` và chỉ chạy `main.py`.

Worker cần `DISCORD_ADMIN_ID` và cấu hình dịch vụ cho các tính năng đang bật. Worker không cần token Discord. Giữ nguyên kiểm tra billing và quota. Khi triển khai riêng, chỉ cấp token cho tiến trình Discord.

## Đồng bộ danh mục

Worker xử lý hàng đợi `catalog_pending` trong cả hai chế độ. Trong chế độ external chỉ tiến trình worker đồng bộ. `once` xử lý tối đa một bước sản xuất và một yêu cầu lập chỉ mục. Khi chạy liên tục, tiến trình kiểm tra lại sau 3 giây nếu hàng đợi trống. Kịch bản, bản thu chờ duyệt, storyboard hoàn tất và các bước đóng gói hoặc duyệt bản dựng Assisted tạo yêu cầu trong giao dịch SQLite. Lệnh dựng và chuẩn bị thumbnail thủ công cũng gửi yêu cầu sau khi tạo file.

Các tín hiệu cùng task được gộp lại. Yêu cầu đến trong lúc quét được giữ lại cho lượt sau. Sau lỗi đọc, thời gian thử lại tăng từ 5 giây lên tối đa 5 phút. Có thể kiểm tra sự kiện `catalog_indexed` và `catalog_retry`. Đồng bộ không tự chia sẻ. File cũ thiếu metadata vẫn cần kiểm tra riêng. Nếu dừng đột ngột giữa lúc ghi file thủ công và gửi yêu cầu, dùng lệnh refresh trong [API](OPERATIONS_API.md).

## Phân công và phục hồi

Discord nhận lệnh, kiểm tra quyền, gửi thông báo từ outbox và xử lý phê duyệt. Các lệnh thủ công như `/video render` và `/visual` vẫn thuộc Discord. Worker luân phiên xử lý từng bước nền. Bản thu cần nghe lại được chuyển cho admin duyệt trước khi dựng.

Khóa hệ điều hành cạnh DB chặn worker thứ hai. Khi dừng bình thường, chờ bước đang chạy kết thúc. Sau sự cố, khởi động lại với cùng DB và thư mục dự án. Job có thể cần chờ hết hạn giữ việc. Không xóa khóa hay tạo lại task. Nếu Discord dừng, thông báo chờ đến khi bot hoạt động lại.

`core/registry.py` quản lý định danh và lịch chạy. Đăng ký agent bằng mã tin cậy trong `workflows/registry.py`, gắn các hàm bất đồng bộ với cấu hình và kho dữ liệu phù hợp. Registry chưa phân quyền giữa người dùng. Cần kiểm thử Linux, sao lưu và phục hồi trước khi vận hành cloud.
