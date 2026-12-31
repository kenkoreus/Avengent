# AVENGENT · Nền tảng quản lý nhiều agent

[Chạy worker riêng và phục hồi hàng đợi](docs/WORKER.md) · [API vận hành nội bộ](docs/OPERATIONS_API.md) · [Đánh giá video Sprint 9](docs/SPRINT_9_REVIEW.md)

**[Bắt đầu sau khi clone hoặc pull Git trên Windows 11](docs/SETUP_WINDOWS.md)**

- Máy mới dùng Python 3.12 x64. Chạy setup.ps1 để tạo môi trường, tải model và tạo .env nếu thiếu.
- Máy đã chạy dự án cần sao lưu dữ liệu, giữ .env và kiểm tra các tên biến mới trong .env.example.
- [Danh sách tệp cần giữ, tệp tạo lại được và các bước kiểm tra](docs/SETUP_WINDOWS.md#phan-loai).

[Roadmap](ROADMAP.md) | [LangGraph setup and rollback](docs/LANGGRAPH.md) | [Kiến trúc và hướng dẫn phát triển](docs/ARCHITECTURE.md)

WORKFLOW_ENGINE defaults to langgraph for new AI tasks. Existing tasks retain their original engine. Both modes use the same business database and guarded generation steps.


AVENGENT là dự án chung. **YouTube Channel Agent** là agent đầu tiên, phụ trách nghiên cứu, kịch bản, sản xuất video và phát triển kênh. Discord là giao diện hiện có. Các sub-agent có thể phục vụ nhiều quy trình.

Mục tiêu production là **100% cloud**. Máy cá nhân chỉ dùng để phát triển và kiểm thử. Hướng dẫn Windows dưới đây dùng cho môi trường phát triển. Phiên bản hiện tại vẫn dùng SQLite và chưa triển khai cloud. Xem [ranh giới nền tảng và agent](docs/ARCHITECTURE.md).

[Thử nghiệm Linux và phục hồi dữ liệu](docs/CLOUD_READINESS.md) · Chưa nghiệm thu production trên cloud.

## Windows 11 setup

Từ PowerShell ở thư mục dự án, dùng Python 3.12 x64 và Python Launcher. Dừng bot và sao lưu dữ liệu trước khi cập nhật. Trên máy mới, điền cấu hình Discord vào `.env` sau bước cài đặt.

```powershell
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File .\setup.ps1
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File .\doctor.ps1
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File .\start.ps1 -CheckOnly
```

Bỏ `-CheckOnly` khi muốn chạy bot thật và tiếp tục các tác vụ đang chờ. Xem [tùy chọn vận hành](docs/SETUP_WINDOWS.md#công-cụ-vận-hành) cho kiểm tra API, test và cài đặt từng phần.

Stop any running bot before switching versions. Keep a backup of the stopped SQLite database including any WAL files. Run from the project root with Python 3.12.

```powershell
# Open PowerShell in the directory containing main.py.
if (!(Test-Path .venv)) { py -3.12 -m venv .venv }
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
if (!(Test-Path .env)) { Copy-Item .env.example .env }
```

Keep your existing .env and database path. Add missing fields from .env.example locally. Set DISCORD_BOT_TOKEN, DISCORD_GUILD_ID and DISCORD_ADMIN_ID. Discord Developer Mode enables Copy ID. Install the bot with bot and applications.commands scopes. Grant View Channels, Send Messages, Embed Links, Attach Files and Read Message History in the private review channel. No Message Content Intent is needed. Do not share keys, the database, or local Google credentials.

AI_ENABLED defaults to false for existing installations. Manual /create-video, /submit-script (up to 1800 characters), /status, /queue, /retry-approval and persistent decisions remain available. Leave the bot offline while configuring it.

## Gemini Free setup

1. In [Google AI Studio](https://aistudio.google.com/apikey) create or select a dedicated project with **no attached billing account**. Verify Free status and availability in your region. Complete verification if required. Never enable billing or link a payment account. If setup asks for billing, stop and keep AI off.
2. Create a Gemini API key in that project and paste it only into GEMINI_API_KEY in .env. Restrict the key to the Gemini API. Set GEMINI_MODEL=gemini-3.1-flash-lite. This is the only model currently allowed for text and JSON under the [Google free-tier pricing table](https://ai.google.dev/gemini-api/docs/pricing#gemini-3.1-flash-lite). Requests for tools, grounding, priority processing, cached content, media or unknown options are blocked before generation. A successful response does not prove free billing. Keep billing unlinked and review provider terms before changing models. For a credential check without inference use `python -m tools.check_gemini --check-only`. The old standalone SDK test now runs offline regression tests.
3. Verify the key's actual project with an authorized Google identity. Set AVENGENT_PROJECT_ID in .env to your project ID (avengent-ai for this installation) to reject unexpected projects. The project ID is an additional check, never billing evidence.

**Minimum Windows setup** ? If you already have a trusted Google authorized_user ADC file, set GOOGLE_APPLICATION_CREDENTIALS to its absolute path or use the default %APPDATA%\gcloud\application_default_credentials.json. Protect the file like a password and keep it outside this repository. Explicit paths take priority and failures never fall back. No CLI runs inside the bot. Only authorized_user credentials are supported. The app does not read service-account keys or contact metadata servers.

Otherwise install the [Google Cloud CLI](https://cloud.google.com/sdk/docs/install) and run these commands once as the Windows user running the bot. Replace avengent-ai for other deployments.

```powershell
gcloud auth application-default login
gcloud auth application-default set-quota-project avengent-ai
```

Use an identity with apikeys.keys.lookup, resourcemanager.projects.get and serviceusage.services.use on the quota project. The verification APIs must be available. If an API is disabled, an authorized project administrator can enable just those APIs using the commands below. Skip this step if already available. Do not link a billing account, accept a paid upgrade or enter payment details. Stop if required.

```powershell
gcloud auth login
gcloud services enable apikeys.googleapis.com cloudbilling.googleapis.com --project=avengent-ai
```

The bot refreshes a Google OAuth token, uses [lookupKey](https://cloud.google.com/api-keys/docs/reference/rest/v2/keys/lookupKey) for the exact Gemini key, then calls [getBillingInfo](https://cloud.google.com/billing/docs/reference/rest/v1/projects/getBillingInfo) for the returned project number. Disable HTTP request tracing because Google lookupKey takes the key in the query string. [Google's billing fields](https://cloud.google.com/billing/docs/reference/rest/v1/ProjectBillingInfo) must show explicit false and an empty or absent account name. A closed linked account also blocks generation. Invalid or missing evidence pauses the task before reserving a call. Free Tier screenshots, STANDARD and prior successful responses cannot verify a current billing link. No successful verification is cached. The check and generation are separate requests, so prevent billing changes administratively as well.

4. Copy the Sprint 2 block from .env.example into your existing .env if absent. Set AI_ENABLED=true after configuration. WIKI_SEARCH=true sends the topic to Wikipedia. Set both WIKI_SEARCH and CROSSREF_SEARCH to false to use only provided materials. Gemini receives the topic, instructions, submitted text, URLs, selected excerpts and revision context. Free services may use submitted content for product improvement. Use only public or authorized non-sensitive material.
5. Start one instance and keep the PC online. Ctrl+C allows the active job to finish.

```powershell
.\.venv\Scripts\python.exe main.py
```

## Video Director v5

Khi tạo storyboard mới, Director ước lượng mốc chuyển hình theo độ dài cụm lời và dấu câu. Với WAV mono 16-bit, bot dò khoảng nghỉ 100–1000 ms, chọn điểm gần nhất trong phạm vi 650 ms và giữ các đoạn nội cảnh trong giới hạn 3–6 giây. Cảnh ngắn dưới 3 giây giữ nguyên. `cut_at` trong storyboard phân biệt đầu cảnh (`scene`), khoảng nghỉ (`pause`) và mốc ước lượng (`phrase`). Dự án thiếu WAV giữ mốc chia đều (`grid`). Đây là cách ước lượng nhịp dựng, không phải căn chỉnh từng từ bằng nhận dạng giọng nói.

Chỉ dẫn `[video: ...]`, `[photo: ...]` và `[graphic]` vẫn được ưu tiên. Khi thiếu chỉ dẫn, bot nhận biết một số mô tả thao tác, cận cảnh hoặc sơ đồ bằng quy tắc tiếng Việt và tiếng Anh. Không tự lấy lời thoại làm truy vấn tìm kiếm. Nếu không có tư liệu phù hợp, bot dùng đồ họa cục bộ. Trong trang duyệt, chọn mốc ở **Nhịp dựng** để xem đề xuất và loại tư liệu đã sử dụng. Các bản cũ không cần tạo lại.

Chạy demo sáu chủ đề với giọng VieNeu đã cài trên máy và cơ sở dữ liệu tạm. Lệnh in thư mục bản dựng chứa `review.html` cùng `video.mp4`.

```powershell
.\.venv\Scripts\python.exe -B -m tools.demo_director --pacing
```

## Video Critic · Kiểm tra bản dựng ngoại tuyến

Mở `review.html` cạnh `video.mp4` và bấm cảnh báo để tua đến vị trí cần xem. Để phân tích lại một thư mục render AVENGENT có `storyboard.json`, `quality.json` và phụ đề tương ứng, chạy lệnh sau trong PowerShell.

```powershell
.\.venv\Scripts\python.exe -B -m tools.video_critic <thu-muc-render>
```

Thay cả phần trong dấu ngoặc nhọn bằng đường dẫn. Lệnh cập nhật báo cáo `critic.json` và trang duyệt, giữ nguyên video và quyết định duyệt. Bot kiểm tra độ thay đổi sáng giữa các khung hình, tư liệu lặp, độ chi tiết nguồn, thời lượng cảnh và tốc độ đọc phụ đề. Để thêm hỗ trợ lời thoại tiếng Việt sau khi cài CLIP cơ bản, chạy lệnh sau một lần.

```powershell
.\.venv\Scripts\python.exe -B -m tools.setup_multilingual
```

Bộ mã hóa [CLIP đa ngôn ngữ](https://huggingface.co/sentence-transformers/clip-ViT-B-32-multilingual-v1) cần khoảng 139 MB. Trình cài kiểm tra SHA-256 của từng tệp. Khi chạy, bot dùng CPU ngoại tuyến. Bot lấy lời thoại từ kịch bản đã chia theo cảnh, không nhận dạng lại âm thanh. Khi thiếu mô hình, bot dùng truy vấn ASCII nếu có CLIP cơ bản. Trường `basis` ghi `narration` hoặc `query` khi chấm thành công.

- Tối đa 12 cảnh có tư liệu, lấy mẫu tại 22%, 50% và 78% thời lượng. Bot so sánh trung vị độ tương đồng và kiểm tra trùng hình bằng dấu vân tay độ sáng cùng màu trung bình. Cảnh đồ họa thuần túy không tham gia bước này. Cần ít nhất hai lời khác nhau để phát hiện lệch ngữ cảnh tương đối.
- Điểm chất lượng hình ước tính đo phơi sáng, tương phản và chi tiết theo trọng số 35/30/35. Điểm có thể thấp với hình tối hoặc tối giản có chủ đích. Không dùng điểm này để tự duyệt.
- Cảnh bị nghi lệch chỉ được thử thay khi cả ba mẫu nghiêng về lời khác trên 0,065 và chênh lệch sau khi trừ trung bình mỗi lời trên 0,035. Khi gỡ cảnh báo này, độ tương đồng với lời gốc phải tăng ít nhất 0,035. Các ngưỡng là quy tắc thực nghiệm.
- Luồng dựng có hỗ trợ thử tối đa hai bản thay thế một tư liệu thư viện tự chọn. Bản thử cần giảm cảnh báo, không phát sinh lỗi mới, không giảm điểm kỹ thuật hay mức kiểm tra CLIP. Điểm chất lượng hình dùng để phân hạng khi hòa và có thể giảm. Xem `repair.json` và duyệt thủ công trước khi tiếp tục.
- Chạy `python -m tools.demo_critic` khi có bộ demo NASA trong `reports/demo-flight` và hai clip cruise, flyby trong `reports/demo-mixed/assets`. Dùng `python -m tools.benchmark_narration <thu-muc-render>` trên bản dựng sáu cảnh để đo thứ hạng lời thoại gốc so với năm lời khác, kể cả cảnh đồ họa.

### Chọn tư liệu, thẩm mỹ và camera

Chạy `python -m tools.setup_aesthetic` sau khi cài CLIP và bộ mã hóa đa ngôn ngữ để thêm [LAION ViT-B/32](https://github.com/LAION-AI/aesthetic-predictor). Tệp được ghim phiên bản và kiểm tra SHA-256. Bộ đọc chỉ lấy hai mảng số trong ZIP. Điểm LAION là dự đoán sở thích thị giác trên khung đã cắt, tách khỏi chỉ số kỹ thuật hình ảnh và không xác nhận nội dung.

- Với nhiều ứng viên có từ khóa tiếng Anh, bot kết hợp 65% tương đồng lời thoại và 35% tương đồng từ khóa. Điểm theo thời gian dùng 70% trung bình và 30% mẫu yếu nhất. LAION chỉ phân hạng các ứng viên cách vị trí đầu tối đa 0,008. Bản sửa giảm quá 0,25 điểm LAION bị loại nếu bản gốc có điểm. Đây là ngưỡng thử nghiệm.
- Khi kiểm tra sau dựng, bot tiếp tục so độc lập với lời thoại để hạn chế thiên lệch do từ khóa. Chạy `python -m tools.benchmark_media <thu-muc-render>` để đo thứ hạng tư liệu đã chọn theo ba cách trên cùng bản dựng. Thứ hạng này đo khả năng tìm lại cảnh gốc, không phản ánh đánh giá của người xem.
- Ảnh đủ lớn trong chế độ không chèn chữ dùng chuyển động zoom theo vùng tương phản cục bộ. Đây chỉ là ước lượng điểm chú ý. Cảnh ảnh nhỏ được giữ tĩnh. Đường cong bậc năm giảm tốc ở hai đầu, giữ nguyên thời lượng và phụ đề.

### Ghép footage với đồ họa và ảnh

Bộ dựng lấy mẫu WebM ở 6 khung/giây để ước lượng màu và chuyển động chung ở hai đầu. Khi đủ tư liệu, bot mượn tối đa sáu khung hình liền kề từ cùng tệp đã chọn, kiểm tra biến động độ sáng rồi căn giữa đoạn hòa hình quanh điểm cắt. Khi không đủ khung hình, phần hòa hình nằm trong đoạn đã chọn. Nếu không đọc được mẫu hoặc hai video nằm sát nhau, bot dùng cách chuyển cũ.

Chỉ lớp đồ họa được điều chỉnh nhẹ màu và dịch chuyển theo hướng ước lượng. Nếu không nhận diện được hướng ổn định, bot giữ camera yên. Hiệu ứng âm thanh tùy chọn bám theo tâm đoạn hòa hình. Kiểm tra `transitions` trong `quality.json` để xem thời điểm, số khung hình, màu, độ dịch chuyển và đỉnh thay đổi độ sáng.

So sánh hai thư mục render cùng mốc cắt với `python -m tools.compare_cuts <ban-cu> <ban-moi>`. Công cụ đo thay đổi độ sáng trung bình giữa từng cặp khung liên tiếp trong vùng ±9 khung quanh điểm cắt. `peak` là giá trị lớn nhất, `variation` là độ biến thiên trung bình giữa các giá trị liên tiếp. Đây là tín hiệu kỹ thuật, cần xem lại nhịp chuyển cảnh bằng mắt.

### Đồ họa chuyển động theo mô tả

Với chỉ dẫn kết thúc bằng `[graphic]`, AVENGENT tìm một quan hệ chuyển động trong mô tả hình ảnh tiếng Việt hoặc tiếng Anh. Ví dụ có thể dùng `[focus] Hạt đi từ trên xuống qua màng lọc [graphic]` hoặc `[focus] Các tia sáng hội tụ sang trái màu vàng [graphic]`. Phần này chạy bằng CPU tại máy, không gửi mô tả cho dịch vụ tìm ảnh. Không chèn tiêu đề vào đồ họa khi dựng ở chế độ không chữ. Phụ đề vẫn hoạt động độc lập.

- Sáu nhóm minh họa gồm quỹ đạo, màng lọc, khuếch tán, hội tụ, phân kỳ và gợn sóng. Hướng trái, phải và từ trên xuống áp dụng cho luồng hạt. Màu ấm dùng từ khóa vàng hoặc cam. Các cảnh cùng thiết kế trong một đoạn lời dùng chung đồng hồ chuyển động.
- Đây là sơ đồ định tính. Số hạt, tốc độ, khoảng cách và màu không biểu diễn số liệu đo. Khi mô tả thiếu hoặc chứa nhiều quan hệ, bộ dựng dùng cơ chế minh họa dự phòng hiện có. CLIP hiện chỉ đối chiếu ảnh hoặc footage nên cần xem trực tiếp các cảnh đồ họa.
- Chạy `python -m tools.demo_diagrams` để tạo sáu cảnh độc lập trong `reports/demo-diagrams` với giọng cục bộ. Demo thêm khoảng nghỉ giữa các chủ đề để giữ thời gian đọc phụ đề. Cần sẵn môi trường TTS, mô hình và FFmpeg. Không thay đổi dữ liệu sản xuất.

### Thứ tự thao tác trong video

Khi có đúng hai vế nối bằng “rồi”, “sau đó”, “tiếp theo”, “kế đến”, “then” hoặc “afterwards”, bộ lập cảnh ưu tiên cắt tại từ nối nếu cảnh dài 6–12 giây, mỗi vế chiếm khoảng 30–70% số từ và kế hoạch cần tối đa hai shot. Dùng hai chỉ dẫn hình riêng ngăn cách bằng `|` để mô tả hai hành động.

Với hai thao tác trong cùng một clip, CLIP đa ngôn ngữ so sánh hai vế với các mẫu đầu và cuối theo thứ tự phát. Khi chọn clip thư viện, kết quả chỉ góp phần phân hạng các ứng viên cách điểm tốt nhất tối đa 0,008. Sau dựng, Video Critic kiểm tra thêm bảy khung hình mỗi clip đủ điều kiện, tối đa ba clip. Trường `action_order` trong `critic.json` ghi nhận `consistent`, `reverse` hoặc `uncertain`. Khi không đủ bằng chứng hoặc nghi đảo thứ tự, trang duyệt đánh dấu thời gian để xem lại. Không tự thay clip vì cảnh báo này.

Đây là đối chiếu tương đối trên ảnh tĩnh. Không có trường `action_order` nghĩa là chưa có kết quả đối chiếu thứ tự. Cần xem lại thao tác nhỏ, các hành động gần giống nhau và cảnh không có từ nối. Dùng `python -m tools.video_critic <thu-muc-render>` để cập nhật báo cáo mà không dựng lại.

### Kiểm tra ngữ cảnh khi chọn tư liệu cục bộ

Khi có bộ mã hóa đa ngôn ngữ, bot chấm cả ứng viên duy nhất. Bot ghép tối đa 12 từ cuối của đoạn trước trong cùng cảnh vào lời hiện tại, rồi đối chiếu thêm tối đa năm cảnh gần có truy vấn ASCII khác nhau. Với mỗi khung hình, bot trừ 65% trung bình điểm các cảnh cạnh tranh để hạn chế hình chung chung. `context_score` là điểm tương đối trong nhóm đó. Không so trực tiếp điểm này giữa các video hoặc với `similarity`.

Nếu cả lời và từ khóa của cùng một cảnh khác đều hơn trên 0,055 ở mọi mẫu, bot loại ứng viên đó. Khi không còn clip đạt yêu cầu, bot thử ảnh đủ điều kiện rồi giữ hình dự phòng nếu cần. Khi mô hình bận hoặc không sẵn sàng, bot vẫn có thể chọn theo metadata và ghi phương thức lựa chọn. Phần kiểm tra sau dựng vẫn đối chiếu lời gốc độc lập.

Trong `library.json` có thể thêm `description` cho mỗi tệp (tối đa 500 ký tự được dùng để đối chiếu). Tiêu đề vẫn phải khớp và tư liệu cần được duyệt sử dụng. Bộ lọc nguồn loại mẫu có trên 95% điểm ảnh gần đen hoặc gần trắng. Cảnh tối hoặc sáng có chủ đích cần được kiểm tra thủ công.

Dùng `python -m tools.benchmark_media <thu-muc-render>` với hai đến sáu cảnh tư liệu có truy vấn ASCII riêng biệt. Công cụ so sánh thứ hạng theo lời, lời kèm từ khóa và ngữ cảnh. Các biến thể từ cùng một video không phải mẫu độc lập.

### Tải thủ công từ Pexels khi chưa có API key

Tìm clip tại [Pexels Videos](https://www.pexels.com/videos/), mở trang clip và dùng nút Free Download để lưu MP4 HD. Kiểm tra [giấy phép Pexels](https://www.pexels.com/license/). Giữ liên kết trang video công khai, tên tác giả và mô tả chính xác. Ví dụ sau dùng giá trị minh họa, cần thay bằng thông tin của clip thực tế.

```powershell
.\.venv\Scripts\python.exe -m tools.footage stage "D:\Media\coast.mp4" data/projects/_footage/coast --title "Ocean waves rocky coast" --creator "Tên tác giả" --source "https://www.pexels.com/video/123456/" --license pexels --seconds 6
```

Xem gói và duyệt trong `library.json`, sau đó thêm `coast` vào `visuals/assets/packs.json` của dự án như hướng dẫn dưới đây. Không cần bật API tự động. Lệnh này cũng hỗ trợ `--license pixabay` với liên kết trang video Pixabay tương ứng.

### Footage từ Pexels và Pixabay

Tính năng tùy chọn, mặc định tắt. Đăng ký khóa qua [Pexels API](https://www.pexels.com/api/) hoặc [Pixabay API](https://pixabay.com/api/docs/). Lưu khóa cho nguồn bạn chọn trong `.env` tại máy. Không gửi khóa qua Discord hay đưa vào Git.

```dotenv
STOCK_VIDEO_PROVIDER=off
PEXELS_API_KEY=
PIXABAY_API_KEY=
```

**Thử theo yêu cầu** với một dự án đã tồn tại. Thay mã dự án trong ví dụ. CLI chọn nguồn theo đối số, chạy được khi chế độ tự động tắt.

```powershell
.\.venv\Scripts\python.exe -B -m tools.stock_video pexels AVG-XXXXXXXX "ocean waves"
.\.venv\Scripts\python.exe -B -m tools.stock_video pixabay AVG-XXXXXXXX "ocean waves"
```

**Chọn cảnh tự động** bằng cách đổi `STOCK_VIDEO_PROVIDER` thành `pexels` hoặc `pixabay` trước khi khởi động bot. Trong lượt chọn trực tiếp hoặc quy trình có hỗ trợ gọi bước chọn nguồn trực tuyến, bot ưu tiên kho đã duyệt. Nếu thiếu video, bot thử một truy vấn hình ảnh công khai cho một cảnh chưa có gói. Không gửi lời thoại. Chỉ sử dụng cho yêu cầu cụ thể của người dùng, tránh tải hàng loạt. Không tự chuyển nhà cung cấp khi thiếu khóa.

- Tối đa tám kết quả tìm kiếm, hai lần thử tải MP4 ngang mỗi lượt, tối đa 64 MB mỗi tệp. Chỉ nhận CDN được cho phép, bỏ qua liên kết ký có tham số và chuyển hướng. Có thể thiếu clip dù trang web có kết quả. Lưu kết quả tìm kiếm đã lọc 24 giờ tại `data/stock-cache`. Tham khảo [Pexels Video API](https://www.pexels.com/api/documentation/) và [quy định cache của Pixabay](https://pixabay.com/api/docs/).
- Bot trích sáu giây giữa clip, bỏ âm thanh, kiểm tra độ nét và chuyển động. Trạng thái `pending` nghĩa là gói mới chờ duyệt, `existing` nghĩa là gói đã tồn tại. `missing_key` báo thiếu khóa, `no_match` báo chưa có clip dùng được, `failed` báo lỗi kết nối hoặc xử lý. Giới hạn 12 gói mỗi dự án.
- Xem video và `library.json` trong `data/projects/AVG-XXXXXXXX/visuals/assets/stock/<mã truy vấn>/`. Đối chiếu tác giả, URL nguồn, từ khóa và điều kiện sử dụng của [Pexels](https://www.pexels.com/license/) hoặc [Pixabay](https://pixabay.com/service/license-summary/). Chỉ đổi `approved` thành `true` khi đã kiểm tra. Gói được xét từ lần chọn tiếp theo cho cảnh chưa có tư liệu. Bản dựng hiện tại và lựa chọn thủ công được giữ nguyên. Trong lúc chờ duyệt, quy trình hiện tại vẫn có thể chọn Commons hoặc đồ họa.

### Nhập MP4 và dùng chung gói tư liệu

Công cụ chạy riêng với Python 3.12 và FFmpeg. Ví dụ PowerShell dưới đây dùng tệp bạn có quyền sử dụng. Thay đường dẫn, tiêu đề và thông tin tác giả theo tư liệu thực.

```powershell
.\.venv\Scripts\python.exe -m tools.footage stage "D:\Media\coast.mp4" data/projects/_footage/coast --title "Ocean waves rocky coast" --creator "Tên tác giả" --source "Camera original" --license owned --start 8 --seconds 6
```

- MP4 cục bộ tối đa 2 GB, tối thiểu 1280 × 720, thời lượng trích 3–10 giây. Công cụ tạo gói mới gồm WebM VP9 không âm thanh và `library.json`. Tệp đầu ra tối đa 8 MB. Gói có sẵn không bị ghi đè.
- `python -m tools.footage search "ocean waves"` thử tìm tối đa 10 kết quả từ [NASA Images API](https://images.nasa.gov/docs/images.nasa.gov_api_docs.pdf). URL candidate là dự đoán, có thể không tồn tại. Đọc [hướng dẫn sử dụng tư liệu NASA](https://www.nasa.gov/nasa-brand-center/images-and-media/) và kiểm tra từng mục. Với liên kết MP4 trực tiếp được hỗ trợ từ images-assets.nasa.gov, thay đường dẫn đầu vào bằng URL và bỏ `--source`, `--license`. Công cụ giới hạn tải 128 MB, không theo chuyển hướng. Nếu gặp 403, có thể dùng bản MP4 cục bộ hợp lệ với `--license NASA-media --source "URL gốc"`.
- Xem clip, thông tin nguồn và kết quả `inspection`. Chỉ đặt `approved` thành `true` trong manifest của gói sau khi xác nhận nội dung và quyền dùng. Để một dự án sử dụng gói, thêm tên vào danh sách JSON `data/projects/AVG-XXXXXXXX/visuals/assets/packs.json`, ví dụ `["coast"]`. Nếu thư mục dự án được cấu hình riêng, đặt `_footage` cạnh các thư mục AVG. Tối đa 32 tên gói và 64 mục được duyệt tính cả thư viện riêng của dự án. Không tự động thay tư liệu đã chọn.
- Với cảnh nghi lệch bắt đầu giữa câu, Video Critic kiểm tra thêm tối đa ba cảnh mỗi bản. Chỉ chuyển thành `context_notes` khi độ tương đồng trung vị tăng ít nhất 0,03 và cả lời kèm ngữ cảnh lẫn truy vấn hình cách kết quả tốt nhất tối đa 0,015 trên cả ba mẫu. Cảnh báo mạnh hoặc kiểm tra thất bại vẫn được giữ. Lưu ý hiển thị theo thời gian trong trang duyệt và không kích hoạt tự thay tư liệu.

## Visual Intelligence · Phối hợp video, ảnh và đồ họa

Assisted dùng thư viện riêng trong `data/projects/<task_id>/visuals/assets/`. Đặt tệp và `library.json` ở đó trước khi duyệt kịch bản. Thư viện không bắt buộc. Không thay thế tư liệu đã chọn hoặc cảnh gắn ảnh cục bộ trong `licenses.json`. Mẫu khai báo dưới đây chỉ dùng cho tư liệu bạn sở hữu.

```json
[
  {"file":"river.webm","title":"River flowing through forest","creator":"Studio A","source":"Local shoot 01","license":"owned","approved":true},
  {"file":"bridge.jpg","title":"Stone bridge over river","creator":"Studio A","source":"Local shoot 02","license":"owned","approved":true}
]
```

- Viết tiêu đề mô tả chủ thể và hành động bằng từ khóa phù hợp với chỉ dẫn kịch bản, ví dụ `[video: river flowing]` và `[photo: stone bridge]`. Cảnh `[graphic]` giữ đồ họa. Các chỉ dẫn được dùng cho mọi chủ đề.
- Xác minh quyền sử dụng trước khi đặt `approved` thành true. Mã giấy phép được hỗ trợ gồm `owned`, `CC0-1.0`, `CC-BY-4.0` và `NASA-media`. Với CC BY cần URL HTTPS. Với NASA cần URL nguồn NASA được hỗ trợ, không suy ra quyền sử dụng từ tên miền.
- Tối đa 64 mục, tên tệp chỉ gồm chữ Latin không dấu, số, gạch ngang hoặc gạch dưới và phần mở rộng. JPEG, PNG hoặc WebM, tối thiểu 1280 × 720, mỗi tệp tối đa 8 MB. Video cần có thời lượng xác định, tối đa 120 giây, tối đa 3840 × 2160. Với WebM trong thư viện, bot thử tối đa ba đoạn ở đầu, giữa và cuối theo độ dài cần dựng. Bot kiểm tra chuyển động, độ nét và thay đổi độ sáng của từng đoạn. Khi CLIP khả dụng và từ khóa là ASCII, bot so sánh các đoạn đạt yêu cầu. Nếu thiếu CLIP, bot ưu tiên độ phân giải và độ nét. Bot bỏ tiếng gốc.
- Bot xét tối đa 32 lượt ứng viên cục bộ mỗi lần, lấy tối đa ba ứng viên phù hợp cho mỗi loại mỗi đoạn. Khi có nhiều lựa chọn và từ khóa ASCII, CLIP cục bộ có thể so sánh các khung hình. Thiếu CLIP thì dùng thông tin tệp và chất lượng. Phép đo thay đổi độ sáng là bộ lọc gần đúng, có thể bỏ qua chuyển động chậm hoặc loại cảnh có đèn flash.
- Giới hạn ba clip mỗi bản dựng. Khi có nhiều chỉ dẫn video, ưu tiên lấy mẫu ở đầu, giữa và cuối nhóm. Nếu thiếu video, bot thử ảnh phù hợp rồi dùng đồ họa. Với `public_visuals:True`, Commons có thể bổ sung tư liệu còn thiếu. Không ép đủ cả ba loại khi thiếu nguồn.
- Trên trang duyệt, mục **Nhịp dựng** ghi mốc cắt trong WebM cục bộ. `source_start` tính theo giây từ đầu WebM đã nhập, `windows_checked` là số đoạn thử trên tệp được chọn. Kiểm tra `quality.json` mục `media` và `selections`, `credits.txt` và trang `review.html`. Demo `python -B -m tools.demo_mixed` cần bộ tệp NASA và WAV đã có trong `reports/demo-flight`. Demo chỉ dùng tệp cục bộ và SQLite tạm.

## Đồ họa chuyển động cục bộ

Ở chế độ `textless`, các cảnh chưa có ảnh hoặc clip sử dụng minh họa thủ tục. Bộ dựng tra gợi ý tư liệu, mô tả hình rồi cụm lời thoại bằng quy tắc Việt/Anh trong `agents/production/motion_art.py`. Các nhóm minh họa gồm phong cảnh, đường sắt, hành trình, mạng kết nối, dạng sóng, cây phân nhánh, lá, khuấy trộn và bánh răng. Khi không nhận diện được, bot giữ đồ họa theo bố cục. Cần xem lại vì một từ khóa có thể có nhiều nghĩa. Hình là minh họa, không phải kết quả mô phỏng vật lý hoặc dữ liệu đo.

Các đoạn cùng mẫu liên tiếp trong một cảnh dùng chung thời gian chuyển động `motion_span`. Điều này tránh bắt đầu lại hoạt ảnh giữa câu. Chuyển cảnh ngang theo hướng di chuyển dành cho hành trình, tàu và bầu trời. Hiệu ứng chiều sâu sử dụng các lớp vẽ riêng. Video thật không được phân tích quỹ đạo vật thể.

Để dựng thử lại một demo thuần đồ họa có `video.mp4`, `voice.ass`, `voice.srt`, `credits.txt`, `storyboard.json` và `quality.json`, chọn thư mục đích mới. Công cụ giữ nguyên track âm thanh và dùng tệp ASS sẵn có.

```powershell
.\.venv\Scripts\python.exe -B -m tools.remix_graphics reports/demo-director/244f562f5571 reports/demo-motion/depth-next
```

## Duyệt video offline

Mở `review.html` ngay trong thư mục chứa `video.mp4` của bản dựng Assisted. Trang đọc video trên máy, có tìm lời thoại, chuyển cảnh và ghi chú tại mốc bắt đầu nhập. Nhấn **Lưu ghi chú** sau mỗi ý rồi **Xuất ghi chú (.txt)** trước khi đóng tab. Trang không thay đổi trạng thái duyệt, không tự sửa nội dung và không tải video lên mạng.

Tạo trang cho bản dựng cũ có `storyboard.json` và `quality.json` bằng lệnh sau. Thay đường dẫn bằng thư mục bản dựng. Nếu MP4 lớn hơn 8 MB, công cụ tạo thêm `review-reel.mp4` ở 480p. Với video dài hơn 40 giây, bản này có bốn đoạn từ đầu đến cuối. Mốc cắt ưu tiên sát đầu câu phụ đề trong `voice.srt` nếu có. Hãy dùng bản đầy đủ để đánh giá độ nét.

```powershell
.\.venv\Scripts\python.exe -B -m tools.review_local "reports/demo-flight/native" --storyboard "reports/demo-flight/storyboard.json" --srt "reports/demo-flight/voice.srt"
```

## Duyệt nhanh trên Discord

Khi có thư mục dự án, `/create-video` mặc định dùng `mode:assisted` cho task mới. Các task cũ và `mode:manual` vẫn dùng quy trình từng bước. Chạy một tiến trình bot. SQLite tự tạo bảng `assisted_runs` khi khởi động.

1. Gửi `/create-video topic:Vì sao lá đổi màu?` trong kênh có quyền xem cả kịch bản và bản dựng. Dashboard cập nhật ngay trên tin nhắn tạo task. Mặc định bot chỉ chọn hình cục bộ và đồ họa. Chọn `public_visuals:True` để cho phép gửi từ khóa tư liệu lên Wikimedia Commons.
2. Duyệt kịch bản bằng các nút trên tin nhắn kịch bản riêng. Nếu AI tắt, cần `/submit-script` trước. Bot kiểm tra định dạng, thời lượng và mức âm thanh của WAV. Nếu đạt, bot tự chạy storyboard, chọn hình, dựng video, kiểm tra kỹ thuật rồi tạo thumbnail và metadata. Nếu audio không đạt bước tự duyệt, bot gửi yêu cầu nghe và duyệt thủ công. Kiểm tra kỹ thuật không đánh giá phát âm hay độ đúng của nội dung.
3. Xem dashboard và tệp đính kèm. Video lớn có bản xem thử 480p, lấy bốn đoạn trải đều khi dài hơn 40 giây, hãy mở MP4 đầy đủ tại đường dẫn trong thư mục dự án. Kiểm tra giấy phép, lời thoại và metadata. Có thể thu lại một cảnh (hook tính là cảnh 1), đổi ảnh bằng từ khóa công khai hoặc bật/tắt hiệu ứng âm thanh và dựng lại.
4. **Chỉ duyệt bản cục bộ** giữ MP4 trên máy. **Duyệt và tải riêng tư** yêu cầu nhập @handle kênh và chọn Có hoặc Không cho nội dung dành riêng cho trẻ em. Bot đối chiếu kênh, tải video riêng tư, đặt thumbnail và kiểm tra HD. Sau khi HD sẵn sàng, công khai và lên lịch vẫn cần thao tác riêng của admin. Nhập thời gian ISO 8601 có múi giờ khi lên lịch.

Tạm dừng có hiệu lực sau bước đang chạy. Nếu bot bị ngắt, đợi lease hết hạn trước khi thử lại. Bot thử lại một lần cho lỗi xử lý tạm thời và có thể dựng lại không hiệu ứng nếu audio bị clipping. Khi YouTube chưa xác nhận thao tác ghi, kiểm tra Studio cùng `/youtube action:status` và `/youtube action:verify` nếu đã có ID. Không gửi lại yêu cầu tải lên khi chưa xác minh. Dùng `/status` để kiểm tra chi tiết.

## Workflow

- /create-video takes topic, optional instructions, references (up to three whitespace-separated public URLs), attachment (one UTF-8 .txt or .md up to 16 KiB), duration (1–15 minutes, default 3), and language (default Vietnamese). The command defers immediately. Research runs after the task is saved.
- The optional [MediaWiki search provider](https://www.mediawiki.org/wiki/API:Search) queries Vietnamese or English Wikipedia for up to two pages. It is a limited encyclopedia search. SEARCH_FAILED reports a search error independently of direct URL retrieval. Gemini does not perform Google Search Grounding. The retriever accepts public IPv4 HTTP or HTTPS on standard ports, checks resolved addresses and each redirect, and caps each page at two redirects, 10 seconds and 768,000 bytes. Use direct UTF-8 pages. Paywalls, JavaScript rendering, binary files and compressed bodies are unsupported. Never supply credentials or signed links.
- /status displays phase, search outcome and pause reason. NEW advances through RESEARCHING and SCRIPT_DRAFTING to WAITING_SCRIPT_APPROVAL. The channel receives a summary, a UTF-8 JSON brief and a Markdown review. Open it in a text editor. Read scenes in order after the hook. Estimated seconds are model scene estimates. Check duration against actual spoken pacing.
- Facts are verbatim quotes matched against saved excerpts. QUOTES_MATCHED confirms text matching only. INSUFFICIENT signals missing evidence or uncited scenes. Interpretations, narration, metadata and user claims require human verification. Treat every downloaded document as untrusted. The model receives no tools or credentials.
- Approve and Reject are final. Revise opens a feedback dialog for generated briefs when AI is enabled. Specify comma-separated fields from titles, audience, objective, hook, scenes, facts, needs_verification, thumbnail, description, tags, checklist. Only those fields regenerate. Include facts and scenes together when changing citations. Manual drafts use the original revision workflow.
- /retry-approval resends an existing pending review in the current trusted channel. Delivery retries after 5 seconds with exponential backoff capped at 5 minutes. An interrupted send can repeat after 120 seconds. Only one decision can commit per version.

## Sprint 2.6 editorial review

Use `/quality task_id:AVG-9EA153B9 version:2` with your own task and optional version. The command is registered in AI mode and is private to the authorized admin. It reads an immutable version without running research, contacting Gemini, modifying the task or resending approval buttons. Older JSON briefs keep their original JSON and receive a separate local Markdown report. Plain manual text scripts retain their original workflow.

New AI versions contain quality and storyboard fields. The outbox sends the JSON and Markdown together. NEEDS_REVIEW flags an editorial issue. READY_FOR_REVIEW means no implemented rule fired. Both require human review and use the existing WAITING_SCRIPT_APPROVAL state and decision buttons. An admin can still approve after checking warnings. The /quality command never schedules generation. If a task or daily limit is already exhausted, submitting AI revision feedback leaves the pending approval intact. Actual calls still require the billing check and an atomic reservation.

The report estimates reading time at 165 whitespace-separated units per minute, including the opening hook. It highlights a difference of more than 20% from target duration and checks each scene separately. Scripted scene time plus the hook defines the planned timeline. These estimates exclude actual voice pacing and pauses. The original estimated_seconds field remains the sum of scheduled scenes for compatibility. Visual cues separated by | are distributed across the shot list. Shot timings and word boundaries are provisional until audio is available.

The score begins at 100. The report lists deductions by rule. Timing, scene pacing, language, missing citations, risky claims, source diversity, outstanding checks, visual detail, metadata and hook length are editorial heuristics. Multiple URL hosts do not guarantee independent reporting. Vietnamese checks detect likely English passages and can miss short phrases. QUOTE_MATCH identifies verbatim text in a matched excerpt. CHECK_MEANING asks the editor to verify the inference. NO_SOURCE marks a sentence without a matched scene reference. Always check the full source before approval.

## Recovery and limits

Migrations add jobs, sources and calls without enqueueing legacy tasks. Original task, event, version and outbox records remain. Legacy drafts overwritten before Sprint 1 cannot be reconstructed. No job runs for old NEW tasks.

When no page yields usable evidence, the bot pauses with RESEARCH_INSUFFICIENT and sends a channel notice. A draft without any matched factual quote also pauses. Use /resume with the existing task ID to retry failed retrievals, or pass references to replace the list of input URLs. A previously failed URL can be updated on successful retrieval. The bot preserves script history and call counters. There is no need to create another task.

BILLING_UNVERIFIED before generation can mean the Windows ADC file is missing. A working Gemini API key alone does not satisfy this application's separate billing check. Check console logs for billing_preflight_failed and complete the local ADC setup above as the Windows user running the bot. Keep billing disabled. To verify without processing tasks, run the following in PowerShell from the project folder.

```powershell
.\.venv\Scripts\python.exe -B -m tools.check_gemini --check-only
```

One consumer processes durable phases with 180-second leases and a 120-second research timeout and a 155-second drafting or improvement timeout. GEMINI_TIMEOUT_SECONDS sets the total Gemini HTTP timeout (90 seconds by default, range 10 to 100). gemini_wait_headers means the client sent request data and is awaiting response headers. It does not establish whether Google processed the request. After a crash, completed phases stay committed. Outside automatic improvement, an interrupted model request pauses as UNKNOWN on lease recovery. An admin may use /resume after reviewing the possible duplicate call. /resume also retries PAUSED tasks after fixing configuration or waiting for quota reset. It does not reset counters. QUOTA indicates a provider limit. BILLING_BLOCKED or BILLING_UNVERIFIED requires checking account settings. INVALID_RESPONSE means schema or evidence checks failed. Never enable paid access to clear a pause.

AI_DAILY_CALLS counts generation attempts across the database per Pacific calendar day. AI_TASK_CALLS includes retries and revisions over the task lifetime. The defaults are 10 and 6. AI_RETRIES defaults to one retry for recoverable errors outside automatic improvement. AI_INPUT_TOKENS defaults to a conservative 32,000 UTF-8 byte estimate including schema and overhead. AI_OUTPUT_TOKENS defaults to 6,000 provider tokens. Large inputs or revisions can exceed limits. Usage and error categories are recorded without raw provider errors or prompts. Keep JSON logs and SQLite files private.

## Offline validation

Both commands use disposable databases and mocked external services. Test discovery is offline. Running -m tools.check_gemini directly without --check-only requests live generation after verification, outside the Discord task budget. The second command runs one example from slash command through approval.

```powershell
.\.venv\Scripts\python.exe -B -m unittest discover -v
.\.venv\Scripts\python.exe -B -m tests.e2e.test_pipeline
```

## Sprint 2.8a · Bộ nhớ cục bộ

Chỉ admin của máy chủ đã cấu hình được dùng lệnh. Phản hồi riêng tư trên Discord. Ghi chú nằm trong SQLite, mặc định không đưa vào prompt, không dùng làm bằng chứng và không ghi tự động từ phản hồi chưa duyệt.

| Lệnh | Tác dụng |
| --- | --- |
| /memory action:save key:PROFILE note:Người mới học AI days:30 | Lưu hoặc thay thế hồ sơ kênh |
| /memory action:save key:STYLE note:Giải thích bằng ví dụ | Lưu phong cách |
| /memory action:save key:AVG-XXXXXXXX note:Giữ cách mở đầu | Thay bằng ID task đã duyệt do bạn tạo. Lưu chủ đề và số phiên bản kèm ghi chú |
| /memory action:search key:AI | Tìm trong khóa, chủ đề và ghi chú. Bỏ key để xem tối đa 5 mục |
| /memory action:view key:STYLE | Đọc một mục |
| /memory action:delete key:STYLE | Xóa ghi chú, giữ nguyên task và các bản script |

Mỗi admin trong một máy chủ có tối đa 200 mục, mỗi ghi chú tối đa 800 ký tự. Thời hạn tính lại khi lưu, mặc định 30 ngày, từ 1 đến 90 ngày. Mục hết hạn bị ẩn ngay và dọn khi ghi hoặc theo giờ lúc bot chạy. Bản sao lưu cũ có thể vẫn chứa dữ liệu. Không lưu khóa hoặc bí mật. Với giới hạn này, tìm kiếm dùng chuẩn hóa Unicode và so khớp chuỗi trong phạm vi admin, chưa cần FTS5.

Khi tạo task, bot cảnh báo riêng nếu chủ đề trùng sau chuẩn hóa với task đã lưu. Task mới vẫn chạy bình thường. Tìm kiếm tự động ưu tiên host khác nhau khi có đủ ứng viên, tối đa 2 URL tìm được. Khác host chưa chứng minh độc lập hoặc đáng tin. Wikipedia vẫn có thể trả 403.

## Sprint 2.8b · Kiểm tra nguồn và tùy chọn bộ nhớ

- Cấu hình mẫu bật CROSSREF_SEARCH=true. Nếu bỏ biến này, mặc định trong mã là tắt. Khi bật, bot gửi tối đa 200 ký tự đầu chủ đề đến [Crossref REST API](https://www.crossref.org/documentation/retrieve-metadata/rest-api/) khi tìm kiếm. Không gửi tệp, ghi chú hoặc lời thoại qua truy vấn này. Dùng được cùng Wikipedia hoặc riêng lẻ. Chỉ lấy DOI để tìm bài, tối đa 2 URL tự tìm trên mỗi lượt cho cả hai dịch vụ. Không dùng metadata làm bằng chứng. Trang đích có thể từ chối truy cập hoặc không có nội dung phù hợp.
- COMPLETED mô tả truy vấn thành công, kể cả trả về rỗng. Hậu tố PARTIAL báo có dịch vụ khác lỗi. SEARCH_FAILED khi tất cả truy vấn lỗi. Xem trạng thái từng URL trước khi duyệt. Nếu thiếu nguồn, bổ sung URL công khai bằng /resume cho task đang chờ nguồn.
- /create-video use_memory:true cho phép gửi PROFILE và STYLE hiện hành của admin trong máy chủ tới Gemini khi viết, viết lại và cải thiện task này. Để tắt, bỏ tùy chọn khi tạo task. Ghi chú theo mã task không được gửi. Xóa ghi chú chỉ ảnh hưởng các yêu cầu tương lai, không thu hồi nội dung đã gửi hay bản thảo đã lưu.
- Báo cáo Markdown ghi dấu hiệu cần kiểm tra như HTTP, nguồn tổng hợp và đoạn trùng. Bộ quy tắc so sánh câu có cùng chuỗi từ nền (ít nhất ba từ) sau khi tách số, từ phủ định và tăng giảm tiếng Việt hoặc Anh. POSSIBLE_CONFLICT chỉ yêu cầu soát lại. Báo cáo hiển thị tối đa 8 cặp đoạn có dấu hiệu mâu thuẫn. Cần đọc ngữ cảnh, đơn vị và thời gian. Không suy ra tính đúng sai, sự độc lập của đơn vị xuất bản hoặc tương đương giữa các bản dịch.

## Hạn mức và tiếp tục công việc

- Admin dùng /quota hoặc /quota task_id:AVG-XXXXXXXX khi AI bật. Discord hiển thị thời điểm làm mới theo múi giờ người xem. Đây là số lượt nội bộ SQLite, gồm cả lần gọi bị lỗi sau khi giữ lượt. Quota Google được áp dụng riêng.
- Lúc 00:00 America/Los_Angeles (14:00 hoặc 15:00 Việt Nam tùy mùa) hoặc khi bot chạy lại sau thời điểm đó, worker tự nhận task PAUSED vì DAILY_LIMIT của ngày trước nếu còn lượt. Bot dùng lại task và nguồn đã lưu. TASK_LIMIT không được làm mới theo ngày. Không tự thử lại lỗi billing, quota nhà cung cấp hoặc kết quả chưa rõ.
- Sau khi tăng AI_DAILY_CALLS (1–500) và khởi động lại, dùng /resume cho task đã dừng trong cùng ngày nếu /quota còn lượt. Không tạo task trùng.
- Có thể đặt WIKI_CONTACT trong .env bằng email liên hệ công khai hoặc URL HTTPS trang liên hệ dự án (có dấu /). Giá trị này được gửi trong User-Agent tới Wikipedia. Không dùng dữ liệu bí mật. Tham khảo [chính sách Wikimedia](https://foundation.wikimedia.org/wiki/Policy:Wikimedia_Foundation_User-Agent_Policy). HTTP 403 vẫn có thể xảy ra. Khi đó dùng nguồn công khai được phép và Crossref.

## Hạn mức Gemini và múi giờ

Cấu hình triển khai dùng 400 lượt/ngày, 15 lượt/task, 2 lần thử lại cho lỗi có thể thử lại, 12 RPM và 200.000 TPM đầu vào. Trần cài đặt tương ứng 500, 20, 3, 15 và 250.000. Giữ các giới hạn thấp hơn nếu dự án được cấp ít hơn. Cài lại requirements.txt để có tzdata trên Windows.

Bot tính ngày theo America/Los_Angeles. Với lượt cũ chỉ có ngày UTC, bot tạm tính cả hai ngày UTC giao với ngày Pacific để tránh bỏ sót. Lượt mới được ghi thời điểm ngay trước khi gửi. SQLite giữ chỗ trong cùng giao dịch kiểm tra hạn mức. TPM dự trù dựa trên kích thước UTF-8 của yêu cầu và phần đệm, có thể cao hơn số token Google đo. Khi chạm trần phút, worker đợi 61 giây rồi thử lại mà không trừ lượt gọi. /quota chỉ theo dõi SQLite này. Kiểm tra giới hạn dự án thực tế tại [AI Studio](https://aistudio.google.com/rate-limit).

## Thử giọng đọc VieNeu v3 Turbo trên Windows

SDK CPU chạy ở môi trường riêng. Lần chạy đầu cần mạng để tải model từ Hugging Face.

~~~powershell
.\.venv\Scripts\python.exe -m venv .venv-tts
.\.venv-tts\Scripts\python.exe -m pip install -r requirements-tts.txt
.\.venv\Scripts\python.exe test_tts.py
~~~

Mẫu được ghi vào data/vieneu_demo.wav. Dùng services.tts.engine.generate_audio(text, output_path, voice="Xuân Vĩnh") để chọn giọng có sẵn. Mã thoát 10 báo lỗi nạp SDK, 11 báo lỗi nạp model, 12 báo lỗi tổng hợp hoặc lưu tệp. Xem [model card và giấy phép](https://huggingface.co/pnnbao-ump/VieNeu-TTS-v3-Turbo).

## Đo tốc độ VieNeu trên Windows

Sau khi cài SDK và chạy mẫu để có model trong bộ nhớ đệm, chạy từ thư mục dự án.

~~~powershell
.\.venv\Scripts\python.exe -B -m tools.benchmark_voice --compare
.\.venv\Scripts\python.exe -B -m tools.benchmark_voice
~~~

Lệnh đầu đọc cùng một đoạn với Xuân Vĩnh, Trúc Ly, Thái Sơn và Thục Đoan, sau đó khởi động riêng cho hai giọng đầu để đo chi phí nạp lại. Lệnh sau đọc 33 cảnh từ tools/voice_sample.txt trong một tiến trình. Cả hai dùng CPU và cache ngoại tuyến.

Mỗi lần chạy tạo thư mục data/benchmark-* mới. metrics.json chứa thời gian nạp, thời gian từng cảnh và bộ nhớ tiến trình. analysis.json tổng hợp thời lượng, tín hiệu và các mốc gần 30, 60, 300 giây. Mỗi mốc tính từ đầu cùng một lượt chạy đến hết cảnh gần nhất, bao gồm thời gian nạp. CPU là thời gian CPU của worker chia cho thời gian tổng hợp và số bộ xử lý logic. Bộ nhớ theo MiB, không gồm Discord hay tiến trình khác.

status.json chứa độ trễ mili giây khi gọi callback /status thật với Discord giả lập và SQLite tạm. Không đo thời gian truyền mạng. Để tạo nhiều cảnh trong một lần nạp, gọi await services.tts.engine.generate_scenes(items, output_dir) với danh sách các dict có text và voice. Thư mục đích phải mới.

## Sprint 3 · Duyệt giọng đọc

Chạy main.py từ môi trường Python 3.12 sau khi chuẩn bị model và .venv-tts theo hướng dẫn trên. Bot tạo bảng voice_jobs khi khởi động. Lần duyệt script mới sẽ tự xếp hàng. Với script đã duyệt trước bản cập nhật, admin dùng /voice task_id:AVG-XXXXXXXX. Lệnh này cũng thử lại bản VOICE_FAILED.

- /status hoặc /audio-status hiển thị phiên bản, số đoạn hoàn tất và thời lượng. Tổng số đoạn gồm mở đầu và các cảnh. Kịch bản văn bản thuần dùng một đoạn số 0.
- Bot gửi WAV và timeline.json vào kênh duyệt. Nếu WAV trên 8 MB, tin đầu chứa 60 giây đầu. Dùng /voice task_id:AVG-XXXXXXXX part:2 để nghe phút thứ hai và tăng số phần để nghe tiếp.
- Duyệt giọng đọc hoặc từ chối sẽ kết thúc bước này. Tạo lại audio mở hộp thoại. Điền 0 cho mở đầu, số cảnh từ 1 cho nội dung hoặc để trống cho toàn bộ. Mỗi quyết định tạo lại sinh phiên bản mới.
- Bản đầy đủ nằm tại data/projects/AVG-XXXXXXXX/audio/v1/narration.wav. timeline.json ghi mốc giây từ số mẫu WAV thực tế và chỉ dẫn hình ảnh theo cảnh. Chuẩn hóa mức âm RMS từng đoạn, có giới hạn đỉnh. TTS tự đọc số, ứng dụng xử lý thêm ngày tháng, phần trăm và một số từ viết tắt.
- Khi tiến trình bị ngắt, bot lấy lại công việc sau khi lease hết hạn (tối đa khoảng 90 giây), dùng các WAV hoàn chỉnh trong .cache-vN. Nếu gửi Discord thất bại, bot tự gửi lại. Nếu Discord đã nhận nhưng bot mất phản hồi, tin có thể trùng. Quyết định cũ bị từ chối theo phiên bản.

## Sprint 4 · Hình minh họa

Sau khi admin duyệt audio, bot dựng thẻ 1920×1080 theo timeline và gửi ảnh tổng quan tối đa 12 cảnh, WebP chuyển động mẫu của cảnh đầu và storyboard.json. Dùng /visual task_id:AVG-XXXXXXXX cho audio đã duyệt từ trước hoặc sau khi thay ảnh. /status hiển thị tiến độ. Cảnh 0 là mở đầu. Visual direction được ghi trong storyboard để biên tập tiếp. Thẻ chỉ hiển thị trích đoạn nếu lời thoại dài.

Ảnh gốc cục bộ đặt trong data/projects/AVG-XXXXXXXX/visuals/assets/ cùng licenses.json. Ví dụ cho cảnh 1

~~~json
{"1":{"file":"photo.png","creator":"Tên tác giả","source":"Bộ ảnh tự chụp","license":"owned"}}
~~~

Chỉ khai báo ảnh bạn có quyền sử dụng. Chấp nhận owned, CC0-1.0 hoặc CC-BY-4.0. Với ảnh bên ngoài, ghi URL nguồn và giữ thông tin tác giả, giấy phép, thay đổi khi xuất video. Bot kiểm tra khai báo, chưa xác thực chủ sở hữu. Tệp PNG, JPEG, WebP tối đa 16 MB và 24 triệu điểm ảnh. Tên tệp chỉ gồm chữ Latin không dấu, số, gạch ngang hoặc gạch dưới và đuôi tệp. Khi thiếu khai báo cho một cảnh, bot tự tạo đồ họa cục bộ. Ảnh được lưu trong visuals/cache, storyboard tham chiếu tệp tương đối. Giữ thư mục cache khi di chuyển dự án.

Chụp vùng màn hình thủ công trên máy, ví dụ cho cảnh 1

~~~powershell
.\.venv\Scripts\python.exe -m tools.capture_visual AVG-XXXXXXXX 1 --box 100 100 1100 700
~~~

Chọn tọa độ trái, trên, phải, dưới. Kiểm tra vùng không chứa thông tin riêng tư trước khi nhập CAPTURE. Xem lại ảnh capture_001.png rồi thêm vào licenses.json. Lệnh Discord không chụp màn hình.

## Tích hợp VieNeu, video và YouTube

Dùng Python 3.12 và cài requirements.txt. Giữ môi trường .venv-tts và model đã tải.
Bot tìm FFmpeg và FFprobe trong PATH, data/bin hoặc bản Windows đã giải nén trong
.venv/Lib/site-packages/static_ffmpeg/bin/win32. Bot không tự tải công cụ.

- Sau khi duyệt script trên Discord, kiểm tra /audio-status và duyệt VieNeu bằng nút.
  Chờ VISUAL_READY trước khi dùng /video. Lệnh /visual không kèm action chạy lại hình cục bộ.
- /voice không kèm action dùng hàng đợi LangGraph. Tham số action dành cho quy trình
  bản thu thủ công tương thích main. Mỗi task chỉ sử dụng một trong hai quy trình.
- Với VieNeu, phần mở đầu có chỉ số audio 0 và là cảnh 1 trong /visual action:plan.
  Cảnh audio 1 tương ứng cảnh 2 trong /visual action:select. Hình Commons đã chọn
  được ưu tiên khi dựng. Nếu chưa chọn, bot dùng khung hình cục bộ.
- SQLite bổ sung bảng khi khởi động. Sao lưu database trước lần chạy trên dữ liệu thật.
- Để kiểm tra ngoại tuyến, chạy các lệnh sau từ thư mục gốc. Demo tạo database tạm,
  giả lập gửi Discord và tạo video, SRT, thumbnail, metadata trong reports/demo-*.
  Không cần OAuth để dựng và duyệt video.

~~~powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -t .
.\.venv\Scripts\python.exe -m tools.demo_video
~~~

## Illustrations with /visual

Set WIKI_CONTACT in .env and restart the bot. Only the configured guild admin
can use this command. Supply task_id with each action after approving /voice.

- plan exports storyboard.json. Each scene starts and ends at the actual audio
  boundaries. With queued VieNeu, scene 1 is the hook (audio part 0).
- search takes scene and optional query. Use short public keywords, e.g. sunflower.
  Without query the first visual suggestion (or manual task topic) goes to Commons.
  WIKI_CONTACT is sent in the Wikimedia User-Agent. Keep private text out of queries.
- select takes scene and page_id from the latest search for this scene. It replaces
  the current choice for the scene. Review the source page and attribution before use.
- preview takes scene and sends the saved still without contacting Commons.

The bot filters JPEG/PNG results for CC0 or CC BY 3.0/4.0 with matching license
links and author metadata. This is a metadata filter, not a rights clearance.
Selected files, source links, and credits live under
data/projects/<task_id>/visuals/v<version>/<revision>/. Run plan for an updated export.

## Render and review

Install requirements.txt and put ffmpeg and ffprobe on PATH (or extract the
Windows essentials build under data/bin/<build>/bin). Use an FFmpeg build with
libx264, AAC and the libass subtitles filter. Restart the bot to sync commands.

1. Optionally, after VISUAL_READY, run /visual action:auto with task_id. This sends the first
   visual suggestion per missing scene to Commons, or supply a public query for
   the batch. It skips existing choices and avoids reusing page IDs and exact
   file bytes. Check the storyboard and credits before use. A failed lookup
   leaves that scene available for a manual choice or an offline text card.
2. /video action:render with task_id renders locally. No search is performed by
   this command. Each scene uses its selected still or a local card. Word counts
   approximate cue times within each measured scene. To mix your own licensed
   audio, place music.wav under the task's audio directory and set music:true.
3. /video action:preview returns the current render, SRT and credits. Large files
   get a 20-second preview. Inspect the full MP4 under data/projects/<task_id>/
   renders/v<version>/<voice_revision>/<render_revision>/ before approval.
4. /video action:approve requires the render revision. Use action:revise with
   revision and feedback to record changes, then edit assets and render again.
   Approval is local. No automatic publishing. Previous renders remain on disk.

Use /visual action:plan to inspect the latest choices. After changing images
or regenerating the voice, render a fresh version. If a Discord interaction
expires during a long render, check /video action:preview before retrying.

## YouTube publishing

Run the bot once after updating so SQLite adds youtube_posts. The Discord
admin can use /youtube with task_id and the following actions.

1. prepare works offline for a locally approved render. Review thumbnail.jpg
   and youtube.json in the render folder. Edit the JSON locally before upload
   if needed. Running prepare again overwrites both files.
2. Enable YouTube Data API v3 in your Google project. Download a Desktop OAuth
   client JSON and store it at credentials/client_secret.json. Set
   YOUTUBE_CLIENT_SECRET, YOUTUBE_TOKEN_PATH and YOUTUBE_ANALYTICS_TOKEN_PATH
   as shown in .env.example. Relative paths use the project root. Unset paths
   use the original %USERPROFILE%\.avengent directory.
   Run .\.venv\Scripts\python.exe -B -m tools.youtube_login and sign in to the
   intended channel. The scope youtube.force-ssl supports upload and later status
   updates. The refresh token stays in youtube-token.json beside the client file.
   Restrict that directory to the bot account. Never post either file to Discord.
3. upload requires confirm PRIVATE-<render_revision> and an explicit kids choice.
   The upload is private. Verify the video, audience, disclosures, credits and
   channel in Studio. Use status for the last locally recorded state and video ID.
4. thumbnail requires THUMBNAIL-<video_id>. To release, choose either public
   with PUBLIC-<video_id> or schedule with SCHEDULE-<video_id> and a future
   ISO timestamp such as 2030-05-01T18:00:00+07:00. Scheduling authorizes automatic
   public release at that time. Manage or cancel schedules in YouTube Studio.
5. A pending state prevents duplicate writes. Use `/youtube action:status` for
   local state. If upload, public release or scheduling is pending with a known
   video ID, use `/youtube action:verify` with the same task ID. This reads
   YouTube once and records success locally only if the video ID, visibility
   and scheduled instant match the original request. It never retries a write.
   For missing IDs, thumbnails, mismatches or a schedule already elapsed, check
   Studio manually. Do not repeat the upload or clear the pending record.

## Sprint 7 — /analytics

Restart the bot after updating. Startup adds performance and growth_proposals
to SQLite. Only the configured guild admin can view or change reports.
The default period covers 28 days through yesterday in Pacific time. Set days
(1–365) and until (YYYY-MM-DD) for a fixed inclusive window. Use the same
window for every video you compare. YouTube reporting can lag behind Studio.

- record accepts task_id, views, minutes (total watch minutes), retention
  (average percentage viewed, e.g. 54.2) and optional ctr (thumbnail impressions
  CTR percent from Studio, e.g. 4.5). Use a script-approved task you own.
  Manual entry works without Google credentials.
- sync reads the linked YouTube video ID and retrieves views, minutes and
  average percentage viewed. Enable YouTube Analytics API and YouTube Data API
  v3, then use the desktop client from the publishing setup and run
  .\.venv\Scripts\python.exe -B -m tools.youtube_login --analytics
  on the bot host. The read-only analytics-token.json stays in the same private
  credentials directory, separate from the publishing token. Provide ctr manually
  for this window if available. Missing CTR preserves any existing value.
- report reads one task. compare ranks up to eight tasks by watch minutes.
  Comparisons use the same calendar window, without adjusting for video age.
- suggest compares average percentage viewed and available CTR with the median
  of other viewed videos. Suggestions are rule-based hypotheses. No Gemini call.
  Use approve with task_id and confirm from suggest within 24 hours. A new report
  write for this admin invalidates outstanding suggestions. Approval appends
  to the task note and sets its expiry to 90 days. View it with /memory.
  PROFILE and STYLE are unchanged. Reports remain separate from memory.

#### Áp dụng gợi ý đã duyệt cho video mới

1. Dùng `/analytics action:record` hoặc `sync` cho ít nhất hai video có lượt xem, cùng admin, máy chủ, ngày kết thúc và số ngày. CTR do admin nhập từ Studio.
2. Chạy `/analytics action:suggest task_id:AVG-XXXXXXXX`. Đọc dòng gợi ý cho `learn_from`. Đây là giả thuyết rút ra từ so sánh trung vị, không chứng minh nguyên nhân.
3. Duyệt bằng `/analytics action:approve task_id:AVG-XXXXXXXX confirm:<mã>`. Thao tác chỉ lưu cục bộ. Nếu không có video đối chiếu, đề xuất vẫn lưu được nhưng không tạo bài học.
4. Khi muốn dùng gợi ý, chọn `/create-video topic:<chủ đề mới> learn_from:AVG-XXXXXXXX`. Thay mã bằng task nguồn. Tùy chọn độc lập với `use_memory` và mặc định tắt. Chỉ một câu biên tập có sẵn về mở bài, tiêu đề hoặc độ sâu của ví dụ được thêm vào ngữ cảnh Gemini. Không chuyển số liệu, ghi chú, mã task hoặc tên video nguồn sang prompt qua tùy chọn này. Không dùng gợi ý làm bằng chứng.

Mỗi task mới gắn với đúng lần duyệt đã chọn. Khi ghi chú hết hạn, bị xóa, bị ghi đè thủ công hoặc gợi ý mới thay thế gợi ý cũ, các lần viết tiếp theo bỏ qua gợi ý cũ. Bản thảo đã tạo vẫn được giữ. Ghi chú tạo trước phiên bản này cần chạy lại suggest và approve để có gợi ý dùng được với learn_from.

- To roll back, restore the previous code and restart. The extra tables are
  additive and can remain in SQLite. No background sync or publishing runs.

## Sprint 5 · Visual Director và kiểm tra bản dựng

Dùng lệnh /visual sau khi duyệt âm thanh. Với bản hình tạo trước Sprint 5.2, chạy lại /visual action:generate rồi chờ VISUAL_READY để dùng kế hoạch mới. Việc dựng lại có thể làm bản video trước hết hiệu lực duyệt. Không cần tạo lại giọng.

- /visual action:plan xuất storyboard. Mỗi cảnh giữ nguyên mốc audio. Shot thường dài 3–6 giây. Cảnh ngắn hơn 3 giây giữ nguyên. Đoạn mở đầu là cảnh 1.
- Gemini có thể ghi [focus], [detail], [question], [steps], [timeline] hoặc [contrast] trước mỗi hướng dẫn hình ảnh trong cùng lượt viết. Tách bằng dấu |. Ví dụ định dạng là `[steps] Trộn bột :: Bát và thìa`. Nhãn do mô hình đề xuất chỉ được dùng nếu xuất hiện trong lời đọc cùng đoạn. Bộ lập kế hoạch chạy offline nếu thiếu chỉ dẫn. Không gọi thêm Gemini và không vượt qua quota để sinh script.
- /visual action:auto tìm ảnh và /visual action:auto-video tìm WebM. Có thể chỉ định scene và query. Nếu bỏ query, mô tả shot đầu có thể được gửi ra Wikimedia, gồm cả thông tin của kịch bản. Chỉ dùng với nội dung công khai. Cấu hình WIKI_CONTACT trước. Nếu không muốn truy cập mạng, chỉ dùng generate và plan.
- Mỗi lượt tự động có giới hạn tìm và tải. Lệnh bỏ qua cảnh đã chọn. Video giới hạn 3 WebM, mỗi file tối đa 8 MB, tối đa 6 giây hình mỗi cảnh, bỏ âm thanh. Xem nguồn bằng /visual action:preview và kiểm tra giấy phép. Dùng search và select để thay bằng ảnh. Khi không có kết quả, giữ hình cục bộ.
- /video action:render dựng MP4. Xem trước bằng /video action:preview. quality.json ghi mức âm, chênh lệch audio/video, các cảnh tĩnh dài và chỉ số phụ đề. selected là chỉ số bắt đầu từ 0 trong attempts. Hội thoại, độ liên quan và giấy phép cần người đánh giá. Không tự duyệt hay tải lên.
- Thử cục bộ bằng python -m tools.demo_director trong môi trường chính khi đã thiết lập VieNeu và FFmpeg. Đầu ra trong reports/demo-director. Không cần Discord hay Google. Khi dựng dài, dành chỗ trống cho các PNG chuyển cảnh. Khi FFmpeg bị dừng, cần gọi lại render. Checkpoint tự phục hồi áp dụng cho giọng đọc và hình, không áp dụng cho MP4 dở dang.

### Chuyển động từng khung hình

Kế hoạch hình dùng kinetic-1 ở 1080p, 30 fps. Mặc định `/video action:render` bật cả `textless:True` và `burn_captions:True`. Bot bỏ tiêu đề, năm, số cảnh và logo chữ trên lớp minh họa, giữ phụ đề theo giọng đọc. Ảnh và video nguồn có thể chứa chữ sẵn. Dùng `textless:False` để bật lại bố cục tiêu đề hoặc `burn_captions:False` để chỉ xuất phụ đề rời. Thumbnail YouTube được tạo riêng.

Dùng `/visual action:direct` trước khi dựng để tìm tư liệu theo mô tả. Với cảnh [video], nếu không có clip khớp hoặc đã đủ ba clip, bot thử tìm ảnh với cùng từ khóa trong giới hạn tìm kiếm. Video nguồn tắt âm, chuyển mờ đầu cuối, giữ khung cuối nếu ngắn hơn cảnh. Nếu thiếu tư liệu, bot dùng đồ họa không chữ. Kiểm tra nội dung và giấy phép thủ công. Xem số lượng clip, ảnh và đồ họa trong `quality.json` và bản xem trước Discord.

MP4 đã dựng vẫn giữ nguyên. Để đổi, dùng /visual action:generate cho task có audio VieNeu đã duyệt, chờ VISUAL_READY, kiểm tra /visual action:plan rồi /video action:render và /video action:preview. Duyệt lại đúng revision. Không thay đổi audio. Thư mục ảnh cục bộ phải giữ nguyên từ lúc tạo hình tới lúc dựng.

Bản mới truyền RGB trực tiếp sang FFmpeg qua pipe, không ghi mỗi frame ra PNG. Chi phí CPU tăng theo thời lượng, thời gian chờ bộ mã hóa tối đa 30 phút. Không cần thêm thư viện hay API. Video không được tự động đăng.

### Sprint 5.4A–B · Chọn tư liệu từng đoạn

Đối với kịch bản mới, Gemini được yêu cầu đề xuất phương án hình ảnh ngay trong lượt viết hiện có. Không có lượt gọi AI riêng để phân tích ảnh. Trong trường visual, dùng dấu | để ngăn cách các đoạn. Ví dụ

~~~text
[focus] bờ sông :: Toàn cảnh bờ sông [photo: river bank] | [detail] mái chèo :: Cận cảnh chuyển động [video: canoe paddling] | [steps] ba bước :: Sơ đồ [graphic]
~~~

Nhãn làm mốc nội bộ để khớp lời đọc và không hiện trên hình ở chế độ mặc định. Cụm tìm kiếm trong chỉ dẫn photo hoặc video phải có 2–5 từ tiếng Anh, chỉ dùng chữ cái ASCII, dấu cách và gạch nối. Chỉ dẫn sai định dạng sẽ ưu tiên đồ họa. Kiểm tra lại storyboard trước khi gửi từ khóa tới Commons.

1. Với bản thu đã duyệt, dùng /visual action:generate, chờ VISUAL_READY rồi xem /visual action:plan. Script cũ không tự được dịch sang tiếng Anh.
2. /visual action:direct chạy theo chỉ dẫn từng đoạn, giữ nguyên tư liệu đã chọn và bỏ qua graphic. Đối với kịch bản cũ có query, direct có thể dùng hướng dẫn hình ảnh làm từ khóa. Không dùng lệnh tìm kiếm với nội dung riêng tư. Có thể chọn cụ thể scene và shot, cả hai đánh số từ 1.
3. /visual action:auto hoặc auto-video ép tìm ảnh hoặc video. Có thể ghi đè query. Tìm kiếm có giới hạn theo từng lượt. Nếu cần, chỉ định số cảnh để tiếp tục. /visual action:search, select, preview mặc định áp dụng cho shot 1 khi bỏ trống shot. Bản thu thủ công cũ chỉ chọn được tư liệu cấp cảnh.
4. Từ khóa được so với tiêu đề và mô tả Commons. Mô tả giúp đối chiếu khi tiêu đề có ít nhất một từ phù hợp. Tiêu đề không liên quan cần duyệt thủ công. Kiểm tra tác giả, giấy phép và ngữ cảnh. Khi tạo lại hình với revision khác, kiểm tra lại lựa chọn từ shot 2 trở đi.
5. Chạy /video action:render để dựng lại sau thay đổi. Bot không tự duyệt hay đăng video.

Kế hoạch hình v4 dùng cụm lời thoại trước ` :: ` để sắp chỉ dẫn về đúng đoạn nếu cụm đó chỉ xuất hiện trong một đoạn. Khi nhiều chỉ dẫn trùng đoạn, bot ưu tiên cụm dài hơn. Đoạn lời đọc `excerpt` lưu trong storyboard giúp xếp hạng cục bộ và không được nối vào truy vấn Commons. Kiểm tra các từ khóa công khai trước khi tìm.

Với `/visual action:direct` và chỉ dẫn `[video: kneading bread dough]`, tiêu đề và mô tả tư liệu phải có đủ từ khóa chính. Bot tránh chọn nhầm poster, logo, sơ đồ hoặc ảnh màn hình khi không được yêu cầu. Nếu clip bị trùng, không tải được hoặc không khớp, bot thử ảnh cùng truy vấn trong giới hạn còn lại. Đây là kiểm tra văn bản, có thể bỏ sót từ đồng nghĩa hoặc chọn sai nội dung thực tế. Xem trước khi duyệt. Kế hoạch cũ vẫn đọc được, dùng `/visual action:generate` để tạo kế hoạch mới từ bản thu đã duyệt.

### Kiểm tra tư liệu trước khi dựng

Khi tự chọn trên Commons, bot lọc giấy phép và độ phù hợp trước. Nếu mức khớp tương đương, bot ưu tiên kích thước 4K, Full HD rồi HD theo thông tin của tệp được tải. WebM tối đa 3840 × 2160 và 8 MB. Lựa chọn thủ công giữ nguyên thứ tự tìm kiếm.

Bot dùng FFmpeg cục bộ lấy một mẫu ảnh hoặc tối đa ba mẫu video. Trường `asset.detail` lưu trạng thái và điểm chi tiết trên vùng giữa khung hình. Nếu điểm dưới 1, bot thử tư liệu khác trong giới hạn ba lượt tải mỗi nhóm và mười lượt tìm hoặc tải mỗi lệnh. Nếu tất cả mẫu đều ít chi tiết, bot giữ mẫu có điểm cao nhất và báo trên Discord. Nếu không đo được, trạng thái là `unavailable`. Ảnh minh họa ít đường nét có thể bị đánh giá nhầm. Hãy xem `/visual action:preview` trước khi duyệt.

Sau khi dựng, `quality.json` lưu `detail.median_edge_px` do FFmpeg đo mỗi giây ở vùng phía trên phụ đề. Độ rộng biên nhỏ hơn thường tương ứng với cạnh rõ hơn khi so cùng cảnh ở cùng kích thước. Chỉ số này khác với điểm chọn tư liệu.

### Xếp hạng hình ảnh bằng CLIP cục bộ

`/visual action:direct` tự dùng CLIP nếu mô hình đã cài, từ khóa chỉ gồm ký tự ASCII và còn ít nhất hai ứng viên sau khi lọc giấy phép, tiêu đề, mô tả và tư liệu trùng. Dùng cụm tìm kiếm tiếng Anh ngắn trong [photo: ...] hoặc [video: ...]. Chọn tự động có thể tải thêm ứng viên trong ngân sách tìm/tải hiện có, tối đa ba tệp mỗi nhóm. Chỉ lưu tệp thắng. Các lựa chọn thủ công được giữ nguyên.

Cài một lần trên Windows với Python 3.12, cần mạng để tải gói và mô hình.

```powershell
.\.venv\Scripts\python.exe -m venv .venv-vision
.\.venv-vision\Scripts\python.exe -m pip install -r requirements-vision.txt
.\.venv\Scripts\python.exe -m tools.setup_vision
```

Công cụ kiểm tra SHA-256 của ba tệp từ Xenova/clip-vit-base-patch32, phiên bản cố định trong tools/setup_vision.py. Dữ liệu khoảng 156 MB trong data/models/clip-b32. Khi chạy, FFmpeg đọc ảnh hoặc tối đa ba khung hình trong sáu giây đầu theo thời lượng shot. ONNX Runtime chạy CPU trong tiến trình riêng, không tải mô hình hoặc gửi hình tới API. Tìm tư liệu trên Commons vẫn cần mạng.

`asset.vision` ghi số ứng viên, số khung đã chấm trên tệp được chọn và độ tương đồng cosine trung bình. Đây là xếp hạng tương đối. Không suy ra phần trăm chính xác hay hướng chuyển động từ điểm này. Nếu thiếu mô hình, đang bận, lỗi hoặc quá thời gian thì giữ thứ tự văn bản. Dùng `/visual action:preview` để xem lại trước khi dựng. Muốn tắt CLIP, dừng bot và đổi tên thư mục .venv-vision trước khi chạy lại.

### Sprint 5.4C–D · Camera và nhấn phụ đề

Khi có ảnh, Kinetic tạo một lớp nền mờ và một lớp ảnh nét di chuyển độc lập. Đây là hiệu ứng chiều sâu hai lớp. Hãy kiểm tra vùng cắt ảnh khi duyệt. Dùng /visual action:generate để tạo lại preview của dự án cũ nếu cần.

Với Kinetic, /video action:render bật highlight mặc định. Dùng highlight:False để giữ phụ đề trắng. File voice.srt vẫn giữ nguyên. File voice.ass đi kèm bản có hiệu ứng. Mỗi phụ đề được chia thành các cụm ngắn, ước tính thời lượng từ cách phát âm và mức năng lượng của giọng đọc trước khi trộn nhạc. Mốc cụm từ có thể lệch với lời nói, đặc biệt ở số và tên riêng. quality.json ghi phương pháp và số cụm, điểm kỹ thuật không đo độ chính xác nhận dạng giọng nói. Không cần tải model mới.

#### Căn từng từ tiếng Việt trên CPU (thử nghiệm)

Với Kinetic, chọn `/video action:render` với `highlight:True` và `word_sync:True`. Mặc định `word_sync` tắt. Thiết lập một lần trong PowerShell tại thư mục dự án (Python 3.12, cần mạng khi cài đặt):

```powershell
.\.venv\Scripts\python.exe -m venv .venv-align
.\.venv-align\Scripts\python.exe -m pip install --index-url https://download.pytorch.org/whl/cpu torch==2.8.0
.\.venv-align\Scripts\python.exe -m pip install -r requirements-align.txt
.\.venv-align\Scripts\python.exe -c "import whisper; whisper._download(whisper._MODELS['base'],'data/models/align',False); print('checksum OK')"
```

Whisper Base căn lời đã có với WAV mono PCM 16 bit theo từng đoạn SRT, chạy ngoại tuyến và kiểm tra SHA-256 trước khi nạp. Các từ được tách theo khoảng trắng. Nếu thiếu model, quá thời gian hoặc worker lỗi, hiệu ứng trở về nhấn cụm. Với kết quả một phần, chỉ các đoạn đạt ngưỡng mới nhấn từng từ. Ngưỡng thử nghiệm gồm điểm xác suất trung bình ≥ 0,35, mốc đầu trong 400 ms và mốc tăng nghiêm ngặt. Hai từ đọc sát nhau có thể được nhấn cùng lúc để giữ mỗi lượt nhấn ít nhất 100 ms. Nếu phải gộp quá hai từ hoặc cả đoạn chỉ còn một nhóm nhiều từ, hệ thống dùng ước tính theo cụm. Màu chữ chuyển trong tối đa 90 ms. Hãy nghe lại để kiểm tra độ khớp.

`quality.json` ghi trạng thái và số đoạn đạt ngưỡng tại `word_sync.matched`. Trong đó `word_sync.grouped` đếm các đoạn có ít nhất một cặp từ nhấn cùng lúc. Trong `alignment.json`, khóa là số thứ tự đoạn từ 0, mỗi hàng chứa thời điểm bắt đầu và kết thúc hiệu ứng tính bằng 1/100 giây từ đầu đoạn, tiếp theo là chỉ số từ đầu và chỉ số sau từ cuối.

### Sprint 5.4E–G · Âm thanh, chuyển động và benchmark

Khi dựng trên Discord, chọn `/video action:render`, nhập `task_id` rồi bật `effects:True` nếu muốn thêm tiếng gió ngắn tại điểm chuyển cảnh. Mặc định tắt. Hiệu ứng tạo tại máy bằng nhiễu lọc, kéo dài 280 hoặc 360 ms. Các lần phát cách nhau ít nhất 4 giây. Bật độc lập với `music`, `highlight` và `word_sync`. Khi trộn, giọng đọc quyết định thời lượng, nhạc nền dùng hệ số 0,10 và bộ giới hạn biên độ đặt ở 0,84 trước khi mã hóa AAC. Kiểm tra âm lượng sau mã hóa trong `quality.json` và nghe thử bằng tai nghe.

Kinetic luân phiên hình minh họa theo từng kiểu bố cục. Tiêu đề chính giữa chỉ áp dụng khi bật lại bố cục có chữ. Ảnh được chọn thủ công vẫn ưu tiên. Không thêm dữ kiện vào lời thoại.

- `effects.count` ghi số hiệu ứng đã trộn khi bật tùy chọn.
- `motion` đo chênh lệch độ sáng giữa khung liên tiếp ở 75% phần trên của MP4, giảm xuống 160 × 68. `near_static_pairs` đếm các cặp có chênh lệch trung bình dưới 0,04. Cảnh báo khi tình trạng này kéo dài từ 1 giây hoặc có bước nhảy trên 35. Cần xem lại cảnh được đánh dấu vì ảnh tĩnh chủ ý cũng có thể kích hoạt cảnh báo.
- `repeated_asset` và `reused_asset` kiểm tra tên tệp lặp liền nhau và cách quãng. Không nhận diện được cùng một ảnh lưu dưới tên khác. Điểm kỹ thuật không đánh giá giá trị nội dung.
- Benchmark lấy tiếng từ MP4 demo 300 giây và lời thoại từ storyboard tương ứng, dựng lại đồ họa tự động với hiệu ứng âm thanh và nhấn cụm. Dùng SQLite tạm, không truy cập bot thật. Thời gian đo từ lúc gọi render đến hết kiểm tra MP4, không gồm tổng hợp giọng và lập storyboard. Chỉ dùng bản thu đã được phép sử dụng, không trộn nhạc sẵn.

```powershell
.\.venv\Scripts\python.exe -m tools.benchmark_kinetic <video.mp4> <storyboard.json>
```

Thay hai tham số trong dấu ngoặc nhọn bằng đường dẫn thực. Kết quả nằm ở `reports/kinetic-benchmark/<revision>/` gồm MP4, phụ đề, `benchmark.json` và `quality.json`.

### Sprint 8 · Chạy thử toàn bộ quy trình ngoại tuyến

Chạy tại thư mục dự án trên Windows với Python 3.12. Cần FFmpeg và FFprobe. Để chạy bản có giọng đọc, cài sẵn VieNeu trong `.venv-tts` và Whisper Base trong `.venv-align` theo hướng dẫn ở trên.

```powershell
# Kiểm thử tự động với âm thanh tổng hợp ngắn
.\.venv\Scripts\python.exe -m unittest tests.e2e.test_release

# Dựng demo bằng giọng VieNeu và kiểm tra Whisper cục bộ
.\.venv\Scripts\python.exe -m tests.e2e.test_release
```

Hai lệnh dùng dữ liệu mẫu về quang hợp, LangGraph, SQLite tạm và FFmpeg thật. Discord, HTTP, Gemini, kiểm tra billing và quyết định của người duyệt được giả lập. Mẫu rất ngắn, không dùng để đánh giá chất lượng viết kịch bản một phút hoặc độ chính xác của nguồn. Không dùng tài khoản YouTube. Bài thử chặn tạo client xuất bản và kiểm tra không có bản ghi tải lên.

Bản có VieNeu lưu kết quả ở `reports/demo-release-<revision>/`. Đọc `rehearsal.json` để biết phạm vi thử nghiệm và `quality.json` để xem cảnh báo. Việc duyệt trong bài thử chỉ tác động dữ liệu tạm. Xem và nghe lại MP4 trước khi cân nhắc dùng nội dung thực tế.

## Sprint 10 · Đối chiếu nguồn

Ứng dụng tạo thêm bảng source_details khi khởi tạo database. Lần thu thập mới
đọc metadata HTML nếu có. Không truy cập lại URL cũ hoặc sửa kịch bản đã lưu.
Ngày đăng là thông tin trang tự khai. Các cảnh báo trùng tác giả, nhà xuất bản
hoặc đoạn trích giúp người duyệt nhận ra nguồn có thể phụ thuộc lẫn nhau.

Báo cáo Markdown đánh số trích dẫn. Một câu khớp nguyên văn vẫn có thể thiếu
ngữ cảnh. Với câu diễn giải, kiểm tra URL của cảnh và các cảnh báo số liệu,
phủ định, xu hướng. Kiểm tra theo quy tắc chỉ hỗ trợ một số cụm từ cùng thứ tự. Báo cáo cũng
cảnh báo nguồn thiếu metadata, ngày đăng sau ngày lấy và đoạn văn gần trùng.
Đây là dấu hiệu để kiểm tra lại, chưa xác định được quyền sở hữu hay uy tín.

### Gợi ý trích dẫn cho câu diễn giải

Đặt SEMANTIC_REVIEW=true trong cấu hình worker để dùng bộ mã hóa đa ngôn ngữ
cục bộ khi đánh giá bản nháp mới. Mặc định tắt để worker không cần môi trường
vision. Mỗi bản nháp xét tối đa 40 câu có URL nhưng chưa khớp nguyên văn và
24 trích dẫn đã tìm thấy trong nguồn. Mỗi đoạn đầu vào lấy tối đa 500 ký tự
và bộ mã hóa cắt ở 128 token. Chỉ gợi ý trích dẫn cùng nguồn của cảnh với
độ tương đồng từ 0,85. Nếu có nhiều trích dẫn hợp lệ trong cảnh,
hai điểm cao nhất phải chênh ít nhất 0,03. Các ngưỡng này còn thử nghiệm.
Nếu mô hình không khả dụng, báo cáo ghi rõ và vẫn dùng kiểm tra theo quy tắc.
Không tự duyệt hay thay đổi điểm. Hai câu trái nghĩa có thể rất gần nhau
nên cần kiểm tra cả phủ định, chiều thay đổi, con số và ngữ cảnh.

### Tra cứu thử bằng mô hình đa ngôn ngữ cục bộ

Dành cho quản trị viên có quyền đọc database. Cần môi trường vision và bộ mã hóa
đa ngôn ngữ đã cài. Thay đường dẫn bằng DATABASE_PATH thực tế và mã task cần tra.

    .\.venv\Scripts\python.exe -m tools.knowledge --db data/avengent.sqlite3 --task AVG-XXXXXXXX --query "Cây hấp thụ ánh sáng như thế nào?"

Lệnh chỉ đọc tối đa 16 nguồn OK gần nhất của một task. Bỏ qua mốc thời gian
không hợp lệ, ở tương lai hoặc đã đủ 30 ngày tính từ lần lấy nguồn. Trường
recheck cho biết hạn cần kiểm tra lại. Lệnh không tự tải lại tài liệu.
Ba kết quả gần nhất có thể vẫn không liên quan. Điểm similarity dùng để xếp
hạng, không biểu thị xác suất đúng. Không dùng đầu ra làm bằng chứng tự động.

### Kiểm định gợi ý nguồn offline

    .\.venv\Scripts\python.exe -m tools.benchmark_review

Lệnh yêu cầu mô hình vision đa ngôn ngữ cục bộ và chỉ đọc câu mẫu trong mã.
Mỗi chủ đề có một nguồn tiếng Anh, một câu diễn giải tiếng Việt, một câu trái
với nguồn và một câu ngoài chủ đề. Mỗi câu được xét với toàn bộ nguồn trong
cùng bộ. Câu trái với nguồn vẫn cần ghép đúng nguồn để người duyệt so sánh.

| Bộ thử | Đúng nguồn | Sai nguồn | Bỏ qua câu liên quan | Cảnh báo đúng loại | Cảnh báo nhầm trên câu diễn giải | Gợi ý ngoài chủ đề |
|---|---:|---:|---:|---:|---:|---:|
| 8 chủ đề ban đầu | 14/16 | 0 | 2 | 7/8 | 0/8 | 0/8 |
| 4 chủ đề bổ sung sau khi chọn ngưỡng | 8/8 | 0 | 0 | 4/4 | 0/4 | 3/4 |

Đây là kết quả một lần chạy với dữ liệu tổng hợp. Bộ bổ sung có ít nguồn
cạnh tranh hơn. Chênh lệch điểm giữa hai nguồn không bảo đảm câu có liên quan.
Khi chỉ có một ứng viên, hệ thống chỉ kiểm tra ngưỡng tuyệt đối. Cần đối chiếu
thủ công trước khi duyệt, kể cả khi không có cảnh báo.

## Sprint 11 · Cấu trúc kịch bản và nhịp đọc

Trong phần hướng dẫn của /create-video, có thể thêm một chỉ dẫn như
`[story:compare] So sánh hai phương án cho người chưa có kinh nghiệm.`

| Chỉ dẫn | Mở đầu | Ví dụ xuyên suốt | Kết |
|---|---|---|---|
| [story:guide] | Vướng mắc | Các bước cùng một bài thực hành | Cách kiểm tra kết quả |
| [story:compare] | Lựa chọn | Dùng chung tình huống và tiêu chí | Khi nào chọn từng cách |
| [story:story] | Bước ngoặt | Diễn biến có nguồn | Hệ quả |
| [story:explain] | Câu hỏi | Đi từ ví dụ dễ đến phức tạp | Trả lời câu hỏi ban đầu |

Khi bỏ trống, hệ thống chọn theo từ khóa trong chủ đề, mặc định giải thích.
Cấu trúc trong báo cáo là đề xuất cho mô hình. Việc cân nhắc hai mở đầu diễn
ra trong cùng yêu cầu viết. Cảnh báo style áp dụng với một số cụm sáo mòn
và câu từ 10 từ trùng giữa các cảnh, tối đa trừ 5 điểm. Vòng chỉnh sửa dùng
ngân sách hiện có. Cần kiểm tra thủ công những câu lặp có chủ ý.

Thông báo duyệt giọng thủ công dùng timeline đo từ tệp WAV của đúng phiên bản
kịch bản. Tối đa ba gợi ý theo độ lệch tuyệt đối, cho mở đầu dài hơn 10 giây
hoặc cảnh lệch quá cả 2 giây và 15% kế hoạch. Không sửa kịch bản đã duyệt.

### Đọc bảng so sánh kịch bản

Nếu có ít nhất hai vòng viết hợp lệ, báo cáo Markdown đánh dấu ✓ ở vòng
có tổng điểm cao nhất. Khi bằng điểm, hệ thống giữ bản trước. Các cột văn
phong, lệch nhịp và nguồn đếm cảnh báo. Số giây âm cho biết dự kiến đọc
ngắn hơn mục tiêu. Dấu — biểu thị thiếu dữ liệu của bản cũ.

Lớp kiểm tra bằng quy tắc so sánh từ và cụm từ liền nhau giữa các cảnh, có chuẩn hóa
một số từ gần nghĩa. Xét 160 câu đầu, mỗi câu dài 10 từ trở lên và không quá
600 ký tự, hiển thị tối đa 8 cặp. Bỏ qua câu hỏi, một số cách mở đầu tổng kết
và cặp khác tín hiệu số liệu, phủ định hay chiều thay đổi. Đối chiếu số câu
trong báo cáo trước khi bỏ lời nhắc. Cách này có thể bỏ sót diễn giải dùng
từ hoàn toàn khác. Không trừ điểm vì gợi ý này. Chỉ gửi gợi ý cho vòng sửa
đã có quyền sửa cảnh, không mở thêm vòng hoặc gọi mô hình riêng.

### Tìm câu gần nghĩa khi ít trùng từ

IDEA_REVIEW mặc định bật cho bản nháp AI mới, độc lập với SEMANTIC_REVIEW.
Có thể đặt IDEA_REVIEW=false để bỏ qua. Trên máy mới, tạo môi trường vision
nếu chưa có, sau đó tải MiniLM và kiểm thử bằng các lệnh sau.

    .\.venv\Scripts\python.exe -m venv .venv-vision
    .\.venv-vision\Scripts\python.exe -m pip install -r requirements-vision.txt
    .\.venv\Scripts\python.exe -m tools.setup_story
    .\.venv\Scripts\python.exe -m tools.benchmark_story

Chỉ lệnh setup_story tải mô hình paraphrase-multilingual-MiniLM-L12-v2
(khoảng 128 MB, ONNX AVX2 và tokenizer) vào data/models/story-minilm.
Worker kiểm tra SHA-256, chạy trên CPU và không tải tệp tự động. Khi thiếu
mô hình hoặc tính toán quá 10 giây, báo cáo giữ kết quả kiểm tra bằng quy tắc.

Lớp này lấy tối đa 48 câu dài 6–50 từ trong 160 câu đầu, ưu tiên phân bố
qua các cảnh. Hai câu phải ở hai cảnh khác nhau, cùng tín hiệu số và phủ định,
không có hướng thay đổi trái nhau và là lựa chọn gần nhất của nhau trong
các cặp đủ điều kiện. Tỷ lệ giao trên hợp của hai tập từ tối đa 35%.

- Ngưỡng cosine thông thường là 0,65.
- Nếu tỷ lệ trùng từ trên 20% hoặc chỉ một câu có tín hiệu xu hướng,
  ngưỡng tăng lên 0,78 để tránh nhầm câu cùng chủ đề.
- Với cặp thông thường đạt từ 0,55 đến dưới 0,65, cần có câu khác để đối
  chiếu và điểm phải cao hơn mọi lựa chọn cạnh tranh ít nhất 0,10.

Tối đa 8 cặp cho cả hai lớp. Gợi ý ngữ nghĩa chỉ xuất hiện trong báo cáo,
không tự trừ điểm hoặc chuyển cho AI sửa.

Chạy lại bằng lệnh sau để tạo reports/sprint11/idea-benchmark.md.

    .\.venv\Scripts\python.exe -m tools.benchmark_story --report

Ba nhóm dùng khi chọn ngưỡng đạt 5/8, 2/6 và 4/6, tổng 11/20 so với 8/20
trước đó. Nhóm mới đạt 3/8. Không có cảnh báo trên 28 cặp đối chứng cùng
chủ đề trong lần thử này. Bộ mẫu nhỏ và tổng hợp, cần kiểm tra thủ công cả những
câu không có cảnh báo, nhất là câu đổi cách phủ định hoặc diễn đạt số bằng chữ.

### Nghiệm thu Sprint 11 ở ngưỡng 95%

Chạy sau khi cài môi trường vision và MiniLM. Chỉ cần lệnh đầu để đo worker
hiện tại. Hai lệnh sau chỉ dành cho thử nghiệm NLI. Lệnh setup_story_nli
tải mDeBERTa khoảng 355 MB. Worker mặc định không dùng mô hình này.

    .\.venv\Scripts\python.exe -m tools.story_acceptance --report
    .\.venv\Scripts\python.exe -m tools.setup_story_nli
    .\.venv\Scripts\python.exe -m tools.story_acceptance --report --nli

Lệnh story_acceptance trả mã 1 nếu không đạt. Đọc báo cáo trong
reports/sprint11/acceptance.md và acceptance-nli.md. Thêm --development
để xem lại nhóm dùng điều chỉnh. Mỗi lượt có 4 nhóm, mỗi nhóm gồm 5 bộ ba
(câu gốc, diễn đạt lại, đối chứng). Mỗi câu được coi là một cảnh riêng.
Recall là tỷ lệ tìm được trong 20 cặp cần phát hiện. Precision là số cặp
đúng chia tổng số gợi ý, tính cả các cặp ngoài danh sách. Cả hai phải
đạt 95% trên ít nhất 20 cặp. Đây là kiểm tra mẫu nhỏ, chưa đại diện cho
kịch bản thật. Các cặp có khác biệt về phạm vi diễn đạt cần người duyệt
xác nhận lại nhãn.

| Bộ cuối | Đúng | Sai | Recall | Precision |
|---|---:|---:|---:|---:|
| MiniLM hiện tại | 12 | 2 | 60% | 85,7% |
| Thử xếp hạng lại bằng NLI | 15 | 6 | 75% | 71,4% |

Trên bộ dùng để điều chỉnh, NLI đạt 18/20 với một cảnh báo sai. Trên 28 bộ
ba cũ, NLI đạt 14/28 với bốn cảnh báo sai. Không dùng các kết quả này để
thay thế nghiệm thu.
