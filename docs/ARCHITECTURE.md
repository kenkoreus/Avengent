# AVENGENT · Cấu trúc theo vai trò agent

[Chạy worker riêng và phục hồi hàng đợi](WORKER.md)

[Hướng dẫn](../README.md) · [Sprint](../ROADMAP.md) · [LangGraph](LANGGRAPH.md)

## Định hướng kiến trúc

AVENGENT là nền tảng chung. **YouTube Channel Agent** là agent nghiệp vụ đầu tiên. Dùng tên này trong tài liệu, giữ nguyên ID tác vụ, tên gói Python, lệnh Discord và cấu hình đã phát hành.

| Lớp | Trách nhiệm | Phạm vi |
| --- | --- | --- |
| Nền tảng AVENGENT | Đăng ký agent, định danh lần chạy, vận hành job, phân quyền, quota, nhật ký và quản lý phiên bản kết quả | Registry đã quản lý các bước chạy của YouTube Channel Agent. [API nội bộ](OPERATIONS_API.md) có quyền theo agent. Hiện chỉ kết nối kho tác vụ YouTube. |
| Agent nghiệp vụ | Chọn quy trình LangGraph, quyết định khi nào cần duyệt và loại kết quả trả về | YouTube quản lý kịch bản, sản xuất, SEO, đăng và phân tích kênh. Agent báo cáo tương lai chỉ cần nghiên cứu và văn bản. |
| Sub-agent và dịch vụ dùng chung | Thực hiện một nhiệm vụ với đầu vào và kết quả rõ ràng | Có thể gọi từ nhiều đồ thị. Hàm xử lý đơn giản không cần một LLM hoặc tiến trình riêng. |
| Tích hợp | Chuyển lệnh Discord hoặc HTTP thành yêu cầu nghiệp vụ, kết nối nhà cung cấp | Kiểm tra danh tính và quyền trước khi thực thi. Giữ việc gửi tin nhắn ngoài logic xử lý nội dung. |

### Bản đồ tái sử dụng

- Đã tách bước thu thập nguồn tại `services.research.sources.collect_sources`. Truyền chủ đề, ngôn ngữ, URL đã kiểm tra giới hạn và nhà cung cấp tùy chọn. Kết quả gồm bản ghi nguồn và trạng thái tìm kiếm. Adapter `research(job, ...)` giữ quy tắc xoay nguồn theo lần thử của workflow cũ.
- Đã tách `services.research.citations.match_quotes` và `check_links` cho tài liệu có danh sách facts và các chuỗi chứa liên kết. Đối chiếu nguyên văn chỉ chứng minh có trích dẫn trong nguồn. `agents.content.fact_checker.verify_sources` kiểm tra thêm trích dẫn từng cảnh của YouTube. Xem ví dụ hai quy trình trong `tests/unit/test_shared_research.py`.
- `services.tts.audio` chuẩn hóa lời đọc và WAV. `agents.production.selection` chọn tư liệu, `agents.production.review` kiểm tra revision và quyết định. Discord giữ xác thực admin. Mọi adapter mới phải tự xác thực và kiểm tra phạm vi trước khi gọi. Khóa duyệt hiện chỉ bảo vệ trong cùng tiến trình.
- `workflows.assisted.ProductionContext` chứa kho dữ liệu, thư mục dự án, ID người vận hành và khóa dùng chung. Có thể gọi `tick(context)` mà không tạo Discord client. Đây là bước xử lý sau duyệt, luồng nhận lệnh, gửi thông báo và khởi động toàn hệ thống vẫn dùng Discord.
- `core.artifacts.manifest` sinh ID ổn định, phân tách theo agent và task. Với `youtube-channel`, một run gồm một phiên bản script và một phiên bản giọng. Các lần dựng thử cùng run giữ phiên bản video riêng. Dùng cặp `artifact_id` và `version` để tra cứu. File `artifact.json` trong thư mục kết quả chỉ mô tả bản gốc. `infrastructure.artifact_catalog` quản lý chia sẻ trong SQLite theo agent và mã phiên bản gắn với nội dung. Adapter YouTube chỉ lập chỉ mục các loại file được phép. Dữ liệu cũ không cần chuyển đổi.
- `services.llm.gateway.Gateway` dùng chung cho mỗi lần suy luận. Tạo một instance cho mỗi lần thử, truyền provider tin cậy, cấu hình và hàm giữ quota đồng bộ đã gắn với job đang sở hữu. Hàm giữ quota chạy trên luồng riêng và trả về ID dương hoặc mã từ chối cố định. Xem ví dụ tóm tắt bài học offline trong `tests/unit/test_llm_gateway.py`.
- Provider phải tự kiểm tra quyền dùng miễn phí trước khi gọi `await before_send()` đúng một lần và trước khi gửi yêu cầu. Gemini giữ kiểm tra billing và giới hạn model. Gateway từ chối kết quả thiếu ID lượt gọi nhưng không thể ngăn một adapter vi phạm hợp đồng tự gửi HTTP. Chỉ dùng adapter đã được kiểm tra.
- Worker lưu kết quả, `gateway.call` và `gateway.usage()` cùng giao dịch hoàn thành job, kể cả khi kiểm tra nội dung thất bại. Chỉ ghi chỉ số và mã lỗi an toàn. Scheduler giới hạn số lần thử lại. Timeout sau khi giữ quota có trạng thái `UNKNOWN` và không tự gửi lại.
- `services.editorial` cung cấp chọn trường cho bản sửa, kiểm tra cấu trúc dữ liệu, ghép với bản trước, tính điểm theo số đơn vị bị ảnh hưởng và lập kế hoạch theo lỗi. Writer giữ prompt và kiểm chứng nguồn. Critic giữ trọng số. Refiner giữ hướng dẫn sửa của kênh. Khi áp dụng cho báo cáo, kiểm tra patch theo schema đã chọn trước khi ghép vào tài liệu đầy đủ. Xem `tests/unit/test_shared_platform.py`.
- `services.media.metrics` tính độ thay đổi độ sáng và tổng hợp độ rộng cạnh. Chính sách lấy mẫu, giới hạn chấp nhận và quyết định duyệt vẫn ở agent video.
- `infrastructure.storage` chọn thư mục project, cung cấp giao diện `MetadataStore.create` cho metadata của một phiên bản. Adapter thư mục tạo file độc quyền. FFmpeg và các model vẫn cần filesystem. Chưa có adapter object storage.
- Giữ publisher, số liệu YouTube, quy tắc thumbnail, SEO và quyết định xuất bản ở agent YouTube. Bài học và tài nguyên riêng phải được giới hạn theo agent và kênh.
- Khi thêm sub-agent, mô tả đầu vào, đầu ra, lỗi có thể thử lại, giới hạn tài nguyên và tác dụng phụ. Kiểm thử bằng ít nhất một tình huống ngoài YouTube cho phần được công bố là dùng chung. Không yêu cầu Discord, thư mục Windows hoặc cấu trúc cảnh video trong giao diện chung.

### Điều kiện nghiệm thu production trên cloud

- Máy cá nhân chỉ phát triển và kiểm thử. Khi tắt máy, cloud phải tiếp nhận lệnh, chạy LangGraph, tạo giọng, phân tích hình, dựng video, phục vụ bản xem trước và nhận quyết định duyệt. Đăng YouTube vẫn cần xác nhận riêng.
- Worker, model, tệp dự án, checkpoint, thông tin xác thực và backup của production phải sẵn có trên cloud. Không dùng tunnel về máy cá nhân, ổ đĩa cá nhân hoặc đăng nhập Google trên máy lập trình làm điều kiện chạy. Giữ nguyên kiểm tra billing và dừng nếu không xác minh được.
- Có thể bắt đầu trên một máy Linux cloud. Tách giao diện, điều phối và worker theo trách nhiệm trước khi tách server. Dùng ID kết quả và phiên bản khi trao đổi giữa worker. Tệp tạm có thể mất, kết quả đã duyệt phải khôi phục được.
- Kiểm thử Linux, khởi động lại worker giữa chừng, khôi phục dữ liệu, chống duyệt trùng và đo tài nguyên trên máy đích. Chưa chọn nhà cung cấp, chưa cấp ngân sách trả phí. PostgreSQL được hoãn, SQLite hiện tại tiếp tục được hỗ trợ trong quá trình phát triển.

## Triển khai hiện tại trên máy phát triển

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

Sau khi duyệt kịch bản, voice_jobs lưu phiên bản và quyền xử lý. production_graph chạy Voice Agent và ghép WAV theo timeline. Discord gửi bản nghe thử để admin quyết định. Luồng Assisted có thể tiếp tục chọn tư liệu, dựng, đánh giá và chuẩn bị gói YouTube. Đăng video cần xác nhận riêng.

## Dữ liệu

- .env ở cạnh main.py. DATABASE_PATH được ưu tiên, đường dẫn tương đối tính từ thư mục gốc.
- Nếu chưa cấu hình, ưu tiên avengent.sqlite3 cũ ở gốc. Cài mới dùng data/avengent.sqlite3. Checkpoint chỉ được tạo khi dùng LangGraph. Giữ cả thư mục data/ khi sao chép mã.
- Khi tạo task qua Discord, bot chuẩn bị data/projects/AVG-XXXXXXXX/ với research, scripts, audio, visuals, subtitles, renders và thumbnails. SQLite vẫn lưu nguồn và phiên bản. Không tự xuất nội dung nhạy cảm ra tệp.
- Dừng bot bằng Ctrl+C trước khi đổi phiên bản. Sao lưu SQLite riêng bằng SQLite Backup API.

Xem [quy trình thử Linux và phục hồi](CLOUD_READINESS.md) trước khi chạy trên máy chủ.

## Kiểm tra ngoại tuyến

~~~powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -B -m unittest discover
.\.venv\Scripts\python.exe -B -m tests.e2e.test_pipeline
.\.venv\Scripts\ruff.exe check .
.\.venv\Scripts\ruff.exe format --check .
~~~

## Tạo phụ đề ngoài luồng YouTube

Dùng cho bản ghi lời nói có mốc thời gian tính bằng giây, bắt đầu tại 0 và liên tục đến hết bản ghi. Mỗi đoạn cần có lời. Nếu có khoảng lặng giữa các đoạn, hãy xử lý mốc thời gian trước khi gọi.

```python
from services.media.captions import Segment, caption_transcript

srt, report = caption_transcript([
    Segment(0, 2.5, "Bài học đầu tiên"),
    Segment(2.5, 5, "Hôm nay chúng ta học cách đặt câu hỏi."),
])
```

Hàm trả về văn bản SRT và điểm phạt của từng phương án ngắt dòng trong `report["attempts"]`. Chỉ số `report["selected"]` bắt đầu từ 0. Thời gian bên trong mỗi đoạn được ước tính theo số từ. Căn theo âm thanh bằng Whisper vẫn thuộc luồng sản xuất. Không cần DB, Discord, FFmpeg hay API để chạy ví dụ này.
