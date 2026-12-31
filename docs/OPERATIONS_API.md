# API vận hành nội bộ

API chạy riêng trên `127.0.0.1` và mặc định tắt. Discord và worker vẫn chạy độc lập. Đây là API dành cho công cụ nội bộ trên máy tin cậy. Không mở Internet, chuyển tiếp cổng, nhúng token vào web hoặc dùng token Discord, Gemini, YouTube. Chưa có đăng nhập trình duyệt hay endpoint xuất bản.

## Phạm vi kênh

Nếu đang dùng dữ liệu cũ, giữ nguyên `.env`. Mặc định `AVENGENT_CHANNEL=legacy` áp dụng cho tác vụ và quyền trước đây. API lọc danh sách, quyết định, lịch sử, chia sẻ và tải xuống theo phạm vi hiện tại. `GET /v1/agents` cho biết `scope`. Một token được cấp Viewer ở kênh A không có quyền ở B trừ khi được cấp riêng. Người dùng không chọn kênh bằng URL hay header.

Khi tạo bản cài đặt cho kênh mới, chọn tên nội bộ cố định gồm 1–64 ký tự ASCII chữ, số, dấu gạch ngang hoặc gạch dưới, ví dụ `AVENGENT_CHANNEL=education-vn`. Cấu hình nhất quán ở bot, worker, API và CLI. Dùng database mới, thư mục project riêng, tài khoản vận hành và thông tin OAuth đúng kênh. Nếu vận hành đồng thời, tách cả bot Discord, thư mục chạy và cổng API. Không trỏ hai kênh vào cùng SQLite. Bot và worker ghi nhận phạm vi ở lần khởi động đầu tiên và từ chối DB đã gắn với phạm vi khác. Đổi tên biến không chuyển dữ liệu và không thay đổi đích xuất bản YouTube. Sau khi khôi phục snapshot, dùng lại đúng tên phạm vi.

## Cấp quyền và khởi động

Dùng Python 3.12 của dự án và database đã khởi tạo. Kiểm tra `DATABASE_PATH` trước khi chạy vì quyết định gửi tới API tác động trực tiếp đến dữ liệu và hàng đợi của database này.

1. Tạo token riêng bằng trình quản lý mật khẩu, ví dụ 64 ký tự chữ và số ngẫu nhiên. Mỗi người dùng token riêng. Chỉ chấp nhận 43–128 ký tự thuộc `A-Z a-z 0-9 _ -`. Giữ token trong trình quản lý mật khẩu.
2. Từ thư mục gốc chạy lệnh cấp quyền trong terminal tương tác. Dán token khi được hỏi, phần nhập được ẩn. Lưu số operator trả về để thu hồi. Mặc định 8 giờ, tối đa 720 giờ. Cấp lại cùng token và agent sẽ thay vai trò và hạn dùng.
3. Khởi động API và dừng bằng Ctrl+C. Chỉ chạy lệnh `grant` khi muốn cấp hoặc thay quyền.

```powershell
.\.venv\Scripts\python.exe -B -m tools.api grant viewer --agent youtube-channel --hours 8
.\.venv\Scripts\python.exe -B -m tools.api serve --port 8765
```

Để cấp quyền vận hành, thay `viewer` bằng `admin`. Admin có quyền trên **các tác vụ của agent trong phạm vi kênh cấu hình cho API**. Lệnh cấp và thu hồi quyền cũng dùng phạm vi này. Thu hồi từ terminal khác, thay `3` bằng số operator thật.

```powershell
.\.venv\Scripts\python.exe -B -m tools.api revoke 3 --agent youtube-channel
```

Token được đối chiếu với SHA-256 trong file `<database>.access.sqlite3` bên cạnh DB. Chỉ cho tài khoản vận hành truy cập thư mục này. Mọi yêu cầu đều kiểm tra quyền, lệnh ghi kiểm tra lại sau khi nhận nội dung. Thu hồi không hủy giao dịch đã bắt đầu. Snapshot nghiệp vụ không chứa file quyền. Khi phục hồi sang máy mới cần cấp lại và lưu bảng đối chiếu operator cũ riêng cho kiểm toán. ID âm trong events biểu thị operator API, ID Discord vẫn dương.

## Gọi API

Client nội bộ gửi header `Authorization: Bearer <token>`. Không đặt token trong URL hay lịch sử lệnh. Không gửi query string hoặc header Origin. Ví dụ đọc danh mục bằng PowerShell 7 trong terminal tin cậy.

```powershell
$credential = Read-Host "API token" -AsSecureString
try {
    Invoke-RestMethod -Uri 'http://127.0.0.1:8765/v1/agents' -Authentication Bearer -Token $credential -AllowUnencryptedAuthentication
} finally {
    $credential.Dispose()
}
```

Chỉ dùng ví dụ HTTP trên loopback của máy tin cậy. Không đổi địa chỉ sang máy khác.

| Phương thức | Đường dẫn | Quyền |
|---|---|---|
| GET | `/v1/agents` | Các agent được cấp quyền, kèm vai trò |
| GET | `/v1/agents/youtube-channel/tasks` | Admin, 10 tác vụ gần nhất |
| GET | `/v1/agents/youtube-channel/tasks/{id}` | Admin, trạng thái và kịch bản hiện tại |
| POST | `/v1/agents/youtube-channel/tasks/{id}/decision` | Admin, quyết định trên phiên bản đang chờ |

Dùng ID dạng `AVG-XXXXXXXX`. Gửi JSON với `Content-Type: application/json`, dưới 16 KiB. Đọc lại bản hiện tại trước khi duyệt. Thay số 1 bằng `script_version` thực tế.

```json
{"version":1,"action":"revise","sections":["hook"],"feedback":"Rút gọn câu mở đầu"}
```

`approve` hoặc `reject` chỉ nhận `version` và `action`. Duyệt có thể kích hoạt tạo giọng và các bước tự động đã cấu hình. Yêu cầu sửa có thể sử dụng quota của worker với task AI. Kịch bản thủ công cần nộp lại thủ công. Nút Discord cũ có thể còn hiển thị, giao dịch kiểm tra phiên bản sẽ chặn thao tác trùng.

HTTP 401 báo token thiếu, sai hoặc hết quyền. 403 báo thiếu quyền thao tác. 404 che agent ngoài phạm vi hoặc task không tồn tại. 409 báo quyết định đã xung đột hoặc bị giới hạn nghiệp vụ. Hãy đọc lại trạng thái trước khi quyết định tiếp. HTTP 503 báo lỗi xử lý. Nếu mất kết nối, kiểm tra trạng thái trước khi gửi lại.

## Danh mục kết quả

Tiền tố của mọi đường dẫn bên dưới là `/v1/agents/youtube-channel/artifacts`. Dùng cùng token như các lệnh vận hành. Các lệnh POST này không cần body. Chỉ admin được dùng POST.

| Lệnh | Tác dụng |
|---|---|
| POST `/refresh/{task}` | Lập chỉ mục một task, ví dụ `AVG-1234ABCD`. Trả số kết quả tìm thấy và số bản mới thêm. |
| GET tại tiền tố | Tối đa 100 mục mới ghi nhận. Admin xem cả bản riêng tư. Viewer chỉ thấy bản đã chia sẻ. |
| GET `/before/{next}` | Trang kế tiếp theo mã `next` của trang trước. Dừng khi mã này là null. |
| GET `/{entry_id}/download` | Tải đúng nội dung của mục được phép đọc. |
| POST `/{entry_id}/share` | Mở quyền đọc cho mọi Viewer của agent. |
| POST `/{entry_id}/revoke` | Thu hồi quyền Viewer, kể cả khi dùng lại đường dẫn cũ. |

**Quy trình**. Worker tự đồng bộ kết quả mới. Với task cũ hoặc file được bổ sung ngoài luồng, admin chạy refresh. Tìm mục theo `task_id`, `kind` và `version`, tải kiểm tra rồi chia sẻ bằng `entry_id`. Mỗi phụ đề, thumbnail và video có mã riêng. Chia sẻ một mục không chia sẻ các mục liên quan, không duyệt sản xuất và không đăng lên YouTube. Kiểm tra kỹ nội dung riêng tư trước khi chia sẻ, nhất là kịch bản đầy đủ và báo cáo. Thu hồi không xóa bản đã tải hoặc ngắt luồng đã bắt đầu.

Kịch bản lấy từ `script_versions`. Với thư mục có `artifact.json` hợp lệ, adapter đọc bản thu `narration.wav`, ảnh xem trước storyboard, video MP4, phụ đề SRT, thumbnail JPEG và các báo cáo `quality.json`, `critic.json`, `repair.json`. Bản cũ thiếu metadata media được bỏ qua. Không quét tùy ý tên file. Lập chỉ mục lại với cùng nội dung không tạo bản trùng. Nội dung thay đổi sinh mã mới riêng tư. Mục cũ vẫn có trong lịch sử, trả HTTP 404 nếu file gốc mất hoặc khác nội dung. Danh mục không thay thế sao lưu.

Lần khởi động tiếp theo sẽ tạo bảng `artifact_versions` và `artifact_events` nếu chưa có. Quyền chia sẻ nằm trong DB nghiệp vụ nên được phục hồi cùng snapshot. Sau khi khôi phục, kiểm tra lại các bản đã chia sẻ trước khi cấp quyền Viewer. Quét một task mỗi lần và tối đa hai lượt tải cùng lúc trong một tiến trình API. Tải file lớn dùng dung lượng tạm xấp xỉ kích thước file để kiểm tra SHA-256 trước khi trả dữ liệu. Không hỗ trợ phát từng đoạn qua HTTP Range.
