# Sprint 2.7 · Hướng dẫn vận hành LangGraph

## Bật thử trên Windows

Bản phát hành hỗ trợ hai engine. Nếu không cấu hình, task mới dùng legacy. Muốn thử LangGraph, hãy dừng bot đang chạy bằng Ctrl+C, kiểm tra đúng thư mục và dùng một cửa sổ PowerShell. Giữ nguyên tệp .env và đường dẫn database hiện có.

```powershell
Set-Location D:\ThinhNQ\Avengent
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -B -m unittest discover
$env:WORKFLOW_ENGINE = "langgraph"
.\.venv\Scripts\python.exe bot.py
```

Hai lệnh đầu sau Set-Location chỉ cần khi cài đặt hoặc cập nhật. Biến PowerShell có hiệu lực trong phiên hiện tại. Sau khi nghiệm thu, có thể đặt WORKFLOW_ENGINE=langgraph trong .env. Khi đổi cấu hình, lưu ý biến môi trường đang đặt trong PowerShell có ưu tiên cao hơn .env.

- Chỉ chạy một tiến trình bot cho một database. Sao lưu trước khi nâng cấp.
- Lúc khởi động, Store.setup bổ sung workflow_threads. Task đã có được gắn legacy. Việc khởi động có thể tiếp tục các công việc đã đến hạn.
- Cần AI_ENABLED=true và đủ điều kiện billing hiện hành để tạo task AI. Script thủ công vẫn đi theo luồng cũ.
- /status hiển thị engine của từng task. /quality và /retry-approval vẫn dùng dữ liệu nghiệp vụ.
- Thử trong kênh riêng bằng một /create-video mới có nguồn công khai được phép sử dụng. Task thật tiêu hao quota. Kiểm tra trạng thái langgraph, kết quả JSON và Markdown, duyệt sau khi khởi động lại và thử Revise nếu đủ lượt. Không nhấn lại khi trạng thái đang đồng bộ.
- Sprint này kết thúc ở duyệt kịch bản. Không có sản xuất hoặc đăng video.

## Cách hệ thống chạy

```mermaid
flowchart TD
    A[SQLite cấp lease] --> B{Engine của task}
    B -->|legacy| L[Điều phối Python]
    B -->|langgraph| G[StateGraph theo task_id]
    G --> R{Phase}
    R -->|RESEARCHING| H[Researcher]
    R -->|SCRIPT_DRAFTING| W[Writer]
    R -->|SCRIPT_IMPROVING| F[Refiner]
    F --> W
    W --> C[Critic]
    H --> S[Giao dịch SQLite]
    C --> S
    L --> S
    S -->|Còn bước nội dung| A
    S -->|Bản duyệt LangGraph| I[interrupt]
    I --> O[Discord outbox]
    O --> D[Admin quyết định]
    D --> Q[Lưu quyết định và tín hiệu trong SQLite]
    Q --> M[Command resume]
    M -->|Revise| A
    M -->|Approve hoặc Reject| E[Kết thúc]
```

- SQLite nghiệp vụ quản lý nội dung, phiên bản, hạn mức, nguồn, trạng thái, quyết định và outbox. LangGraph điều phối các node trong từng phase được cấp lease. Các phase cùng dùng ContentStep và luật chấm điểm hiện hành. Supervisor dùng điều kiện, không gọi thêm LLM để chọn bước.
- Mỗi task có thread_id bằng task_id. File checkpoint cùng thư mục database, mặc định avengent.sqlite3.checkpoints.sqlite3. VideoState chỉ lưu task_id, phase, version, step, decision, failed. Nội dung, phản hồi và khóa không được đưa vào state. Tắt tracing bên ngoài trong khi chạy graph.
- Các node tái sử dụng chức năng hiện có. Khi restart, worker bắt đầu từ phase mà SQLite đã xác nhận. Không phát lại checkpoint của writer để khôi phục một lần gọi API. Nếu mất tiến trình sau khi giữ quota, hệ thống dùng UNKNOWN hoặc trả bản nháp hợp lệ tốt nhất trong vòng tự sửa. Không thể đảm bảo dịch vụ bên ngoài chưa xử lý yêu cầu mất kết nối.
- Bản duyệt chỉ được lấy khỏi outbox để gửi sau khi interrupt đã được lưu. Nút Discord vẫn kiểm tra quyền, trạng thái và version. Sau khi ra quyết định, tín hiệu chờ đồng bộ được ghi cùng giao dịch. Worker tiếp tục graph bằng Command và chặn chạy lượt sửa trước khi đồng bộ xong.
- Nếu thiếu checkpoint khi áp dụng quyết định, hệ thống dựng lại riêng điểm chờ cho đúng version. Tín hiệu chưa được xác nhận sẽ được thử lại sau 15 giây khi gặp lỗi, hoặc sau khi lease 60 giây hết hạn nếu tiến trình chết. Gửi Discord vẫn có thể lặp khi sự cố xảy ra sau khi gửi và trước khi xác nhận.

## Xử lý lỗi và quay lại

- CHECKPOINT_ERROR trước khi gọi Gemini: kiểm tra dung lượng, quyền ghi thư mục, khả năng mở SQLite và phiên bản thư viện. Chỉ dùng /resume sau khi khắc phục lỗi và xác nhận task đang PAUSED.
- UNKNOWN: kiểm tra quota và log trước khi quyết định /resume. Không tự động gọi lại.
- workflow_sync_failed: kiểm tra file checkpoint và quyền ghi. Sau khi khắc phục, worker tự đồng bộ lại. Không cần tạo task mới, sửa database hay bấm lại nút.
- Để ngừng cấp task mới cho LangGraph, dừng bot rồi chạy trong cùng cửa sổ:

```powershell
$env:WORKFLOW_ENGINE = "legacy"
.\.venv\Scripts\python.exe bot.py
```

Task đã gắn langgraph vẫn dùng LangGraph. Giữ thư viện và file checkpoint cho tới khi các task đó hoàn tất. Không chạy mã trước Sprint 2.7 trên DB có task LangGraph đang xử lý. Nếu phải phục hồi toàn bộ, dừng bot, giữ bản sao dữ liệu hiện tại, phục hồi mã và snapshot tương ứng vào thư mục riêng, kiểm tra các thay đổi sau thời điểm sao lưu trước khi chuyển đổi. Không ghi đè DB hiện tại hay khôi phục bộ đếm quota cũ để chạy thêm.

Bản sao trước migration trong backups/ gồm mã, cấu hình mẫu, danh sách phiên bản thư viện và snapshot.sqlite3. Giữ riêng tư vì snapshot chứa dữ liệu task. Không có .env trong bản sao. Khi tự sao lưu về sau, giữ cả hai DB và các file WAL liên quan, tốt nhất khi bot đã dừng.

