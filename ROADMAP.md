# AVENGENT · Checklist phát triển

AVENGENT là nền tảng nhiều agent. Sprint 1–8 ghi lại quá trình xây dựng agent đầu tiên **YouTube Channel Agent**. Discord là một giao diện điều khiển. Mọi bản xuất bản YouTube đều cần xác nhận riêng.

**Production chạy hoàn toàn trên cloud.** Máy cá nhân chỉ dùng để phát triển và kiểm thử. Đây là tiêu chí thiết kế cho mọi sprint mới, chưa phải trạng thái triển khai hiện tại. Xem [kiến trúc và bản đồ tái sử dụng](docs/ARCHITECTURE.md).

Dấu [x] ghi nhận phần đã triển khai. Xác nhận chạy thật và chuyển đổi production có mục riêng.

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
- [x] Chọn Xuân Vĩnh (nam miền Bắc) làm giọng mặc định cho cả đoạn đơn và nhiều cảnh
- [x] Kiểm tra CPU, RAM và giấy phép giọng có sẵn của VieNeu v3 Turbo. Chạy ONNX CPU trên Ryzen 7 5700U. GPU chưa thử.
- [x] Tạo mẫu WAV cục bộ ngoại tuyến 48 kHz, 3,36 giây trong data/vieneu_demo.wav
- [x] Chọn TTS cục bộ, tạo từng cảnh, chuẩn hóa và ghép âm thanh
- [x] Đo thời lượng thật, đồng bộ timeline theo cảnh và gửi bản nghe thử qua Discord giả lập
- [ ] Nghiệm thu nghe và thao tác trên Discord thật
- [x] Duyệt giọng đọc hoặc tạo lại từng phần

## Sprint 4 · Hình minh họa
- [x] Tra cứu kho ảnh cục bộ theo cảnh, kiểm tra và lưu khai báo giấy phép
- [x] Dựng thẻ hình cục bộ và công cụ chụp vùng có xác nhận
- [x] Bố cục 1080p, thông số chuyển động, WebP mẫu và bộ nhớ đệm tài sản
- [ ] Nghiệm thu trên Discord và thử công cụ chụp vùng thật

## Tích hợp main 93bda32 và VieNeu

Các mục đã tích phản ánh kiểm thử cục bộ. Discord và Google được giả lập.
- [x] Tương thích voice_reviews, voice_jobs, visual_jobs và timeline có hook
- [x] Hỗ trợ tìm và chọn ảnh Commons theo yêu cầu, giữ hình mặc định cục bộ

## Sprint 5 · Dựng video
- [x] FFmpeg, timeline, phụ đề tự động và chuyển cảnh
- [x] Trộn âm thanh với nhạc có quyền sử dụng
- [x] Render 1080p, kiểm tra bằng FFprobe và lệnh xem trước Discord
- [x] Duyệt video hoàn chỉnh hoặc yêu cầu sửa

## Sprint 5.1 · Nghiệm thu video dài

- [x] Dựng thử từ bản sao AVG-EA6648D6 v1 với ví dụ bổ sung trong tools/acceptance_example.txt.
- [x] Đo CPU, RAM, thời gian VieNeu, kiểm tra phụ đề và chia bản nghe theo phút.
- [x] Mô phỏng ngắt sau ba clip, mở lại SQLite thử nghiệm và xử lý tiếp từ checkpoint.
- [ ] Nghe lại phát âm tên riêng và nhịp đọc. Kiểm tra bố cục phụ đề trên thiết bị di động.
- [x] Tắt tiến trình sau khi ghi kế hoạch, mở lại SQLite và tiếp tục sau khi lease hết hạn trên dữ liệu thử.
- [ ] Nghiệm thu Discord thật với kênh thử được cấp quyền.

Chạy lại ngoại tuyến bằng `.\.venv\Scripts\python.exe -m tools.acceptance_video` từ thư mục dự án.
Công cụ cần dữ liệu phiên bản nêu trên trong avengent.sqlite3 (chỉ đọc), VieNeu đã tải và FFmpeg.
Dữ liệu thử nằm trong reports/demo-sprint51/runs, tách biệt khỏi task gốc.
Ví dụ minh họa và phần duyệt giả lập chỉ dùng cho nghiệm thu.

## Sprint 5.2 · Chuyển cảnh
- [x] Dựng 1080p 30 fps, bỏ nháy đen và zoom chữ, giữ mốc thoại theo từng cảnh.
- [x] Tách chữ, số và hình trên thẻ AVENGENT. Ảnh dùng chuyển mờ trực tiếp.
- [x] Rút gọn nội dung thẻ, chừa vùng dưới cho phụ đề, xem khung hình thu nhỏ.
- [ ] Nghiệm thu trên thiết bị di động thật.

### 5.2A · Visual Director
- [x] Dùng hướng dẫn hình ảnh trong cùng lượt viết Gemini và bộ lập kế hoạch cục bộ cho script cũ.
- [x] LangGraph, checkpoint theo timeline, định thời từng shot theo bản thu, sáu bố cục.
- [x] Thử nội dung tiếng Việt về khoa học, ẩm thực, lịch sử, giao thông, âm nhạc và thực vật.

### 5.2B · Motion Graphics
- [x] Chuyển lớp chữ và biểu tượng riêng, pan/zoom nhẹ, tiến trình, sơ đồ và so sánh.
- [x] WebP minh họa, 1080p 30 fps và phụ đề theo giọng đọc.

- [x] Chuyển động liên tục theo đồng hồ audio, typography theo dòng, camera ảnh và chuyển lớp. Đối chiếu demo 6 chủ đề cùng bản thu.
- [x] Đo hiệu năng dựng 5 phút với kinetic-1, xem kết quả 5.4G.

### 5.2C · Tư liệu
- [x] Lệnh admin tìm ảnh và WebM có điều kiện giấy phép. Lưu nguồn, tác giả, thời điểm, chống trùng.
- [x] Thử tải ảnh và WebM thật từ Commons. Kiểm thử chèn WebM bằng clip tự tạo.

### 5.2D và 5.3 · Kiểm tra và tự cải thiện
- [x] Kiểm tra thời lượng, âm lượng, cảnh dài, lặp ảnh, tốc độ đọc và tính toàn vẹn SRT.
- [x] Tự chia lại phụ đề tối đa một lần nếu có lỗi trình bày. Chọn điểm tốt hơn và gửi quality.json.
- [x] Dừng ở bước chờ duyệt. Điểm kỹ thuật không xác minh nội dung, quyền sử dụng hay thẩm mỹ.


## Sprint 5.4 · Chọn tư liệu và dựng video
- [x] 5.4A · Tìm ảnh và WebM theo từng shot, xếp hạng bằng tiêu đề và mô tả, giữ lựa chọn thủ công và hình dự phòng.
- [x] 5.4B · Thêm hướng dẫn chọn photo/video/graphic vào lượt viết hiện có. Xử lý offline qua Visual Director và lệnh direct của admin.
- [ ] Kiểm tra chỉ dẫn từ Gemini thật trên nhiều ngôn ngữ, đánh giá độ liên quan bằng người duyệt.
- [x] 5.4C · Camera hai lớp cho ảnh, nền mờ, chuyển động có tăng giảm tốc.
- [x] 5.4D · Nhấn cụm từ bằng ASS theo năng lượng giọng đọc, có tùy chọn tắt.
- [x] 5.4D · Tùy chọn căn từng từ bằng Whisper Base trên CPU và tự chuyển về cụm theo từng câu.
- [x] 5.4D · Chuyển màu phụ đề, gộp cặp từ đọc nhanh. Thử trên audio demo 5 phút với 104 đoạn SRT, 73 đoạn đạt ngưỡng Whisper (42 có gộp từ), 31 dùng nhấn cụm ước tính.
- [ ] 5.4D · Nghe và kiểm tra trực quan độ khớp trên demo và video dài, đặc biệt ở số và tên riêng.
- [x] 5.4E · Hiệu ứng âm thanh và kiểm soát âm lượng.
- [x] 5.4F · Kiểm tra chất lượng chuyển động và mức lặp hình.
- [x] 5.4G · Benchmark Kinetic với bản dựng 5 phút.

Bản thử cục bộ `reports/kinetic-benchmark/d25821ecaeb7` dùng dữ liệu demo 5.1, không gọi dịch vụ bên ngoài. Dựng và kiểm tra trong 386,86 giây trên máy phát triển khi có tiến trình khác cùng chạy. Video 1080p 30 fps có 71 shot, 9.000 khung hình, 47 hiệu ứng âm thanh và 106 đoạn phụ đề nhấn cụm. Chênh lệch thời lượng hình và tiếng 0 ms. Chuỗi gần tĩnh dài nhất 400 ms. Điểm 96/100, trạng thái REVIEW. Xem `review-fast.mp4` để kiểm tra các đoạn 8, 9, 63 và 89 vượt 22 ký tự/giây. Xem lại tiêu đề tự trích có thể bị cụt nghĩa. Mẫu 6 chủ đề có Whisper nằm tại `reports/demo-motion/9a0ad708d6b6`. Còn nghiệm thu bằng tai, điện thoại và Discord thật.

- [x] Bỏ chữ trên lớp minh họa mặc định, giữ phụ đề. Ưu tiên WebM cho cảnh hành động, tìm ảnh nếu không có clip khớp.

## Sprint 6 · YouTube
- [x] OAuth tối thiểu quyền, thumbnail, SEO, mô tả và chương video
- [x] Xác nhận trước khi tải lên riêng tư
- [x] Lên lịch và yêu cầu xác nhận riêng trước khi công khai
- [x] Chống tải trùng, lưu ID và nhật ký xuất bản
- [x] Đối chiếu ID, quyền riêng tư và thời điểm lên lịch. Thử khôi phục qua `/youtube action:verify` bằng API giả lập, không gửi lại lệnh ghi.

## Sprint 7 · Phân tích và cải thiện
- [x] Lượt xem, CTR, thời gian xem và tỷ lệ giữ chân
- [x] So sánh hiệu suất và đề xuất chủ đề
- [x] Cập nhật bộ nhớ dài hạn sau khi quản trị viên duyệt
- [x] Chọn gợi ý đã duyệt theo task bằng `learn_from`, kiểm tra hạn dùng khi viết và tách khỏi dữ liệu bằng chứng.

## Sprint 8 · Nghiệm thu xuyên suốt

- [x] Chạy từ lệnh tạo chủ đề giả lập qua LangGraph, duyệt kịch bản, mở lại SQLite, tổng hợp giọng, duyệt giọng, dựng MP4 và chuẩn bị gói YouTube.
- [x] Kiểm tra chưa duyệt thì không tạo giọng, không tạo hình hoặc không chuẩn bị metadata tương ứng. Từ chối mã revision sai và đảm bảo không tạo yêu cầu đăng.
- [x] Demo ngoại tuyến dùng VieNeu và Whisper thật tại `reports/demo-release-5d0efabbd69c/`. Thời lượng 4,16 giây, 2/3 đoạn căn theo giọng, 1 đoạn dùng nhấn cụm, REVIEW vì phụ đề nhanh.
- [x] Không hiển thị tiêu đề trích từ lời đọc trên lớp minh họa mặc định. Bố cục cũ tùy chọn vẫn có thể cắt cụm từ.
- [ ] Nghiệm thu với kịch bản đầy đủ, nguồn thật và quyết định duyệt của admin khi có quyền.

- [x] Ghép chỉ dẫn B-roll theo cụm lời thoại, xếp hạng bằng ngữ cảnh cục bộ và lọc kết quả thiếu hành động. Kiểm thử bằng metadata mô phỏng.
- [x] CLIP ViT-B/32 INT8 chạy CPU để xếp hạng ảnh và khung WebM trong /visual direct. Thử cục bộ 4 ảnh và 3 đoạn cắt từ demo, chưa đánh giá chuyển động phức tạp.
- [ ] Đánh giá mức phù hợp của clip thực tế với lời thoại sau khi kiểm tra giấy phép.

## Sprint 8.5 · Nền tảng dùng chung và chuẩn bị cho cloud

- [x] Tách thu thập nguồn và kiểm tra trích dẫn khỏi cấu trúc job và cảnh video. Kiểm thử chung với tài liệu văn bản và kịch bản.
- [x] Tách chọn tư liệu và duyệt bản dựng khỏi Discord. Luồng Assisted nhận `ProductionContext` và được kiểm thử khi mở lại SQLite.
- [x] Đăng ký YouTube Channel Agent và tách [worker](docs/WORKER.md) khỏi Discord trên cùng máy. Kiểm thử khóa tiến trình và mở lại SQLite.
- [x] [API vận hành nội bộ](docs/OPERATIONS_API.md) có xác thực, quyền theo agent và kiểm thử tranh chấp duyệt giữa hai tiến trình. Vẫn giới hạn một worker sản xuất.
- [x] Gắn định danh riêng tư cho bản thu, storyboard và video mới của luồng sản xuất. Kiểm thử hai agent có cùng mã task.
- [x] [Danh mục kết quả](docs/OPERATIONS_API.md#danh-mục-kết-quả) riêng tư theo agent và từng phiên bản. Admin cập nhật theo task, chia sẻ và thu hồi quyền tải.
- [x] Đồng bộ kết quả mới qua hàng đợi SQLite, thử lại và kiểm tra phiên bản đến trong lúc quét.
- [x] Phân quyền API theo kênh, giữ tác vụ cũ tại `legacy`. Bot và worker kiểm tra ràng buộc một kênh trên mỗi DB.
- [ ] Trước khi dùng nhiều kênh trên cùng worker cần tách Discord, bộ nhớ, thư mục media và OAuth theo kênh. Hiện triển khai riêng cho từng kênh.
- [x] Tách chuẩn hóa phát âm và WAV sang `services/tts/audio.py` để dùng cho tài liệu ngoài video.
- [x] Tách tạo và đánh giá SRT sang `services/media/captions.py`. Kiểm thử với bài học âm thanh và luồng video.
- [x] Tách LLM Gateway cho mỗi lần gọi, dùng chung kiểm soát token, giữ quota và phân loại lỗi. Giữ kiểm tra billing ở adapter Gemini và giao dịch hoàn thành tại worker.
- [x] Tách chọn trường, ghép bản sửa, chấm điểm và lập kế hoạch sửa. Kiểm thử lại với báo cáo văn bản. Tách đo chuyển động và độ mờ khỏi chính sách duyệt video.
- [x] Cho phép thư mục project trên ổ bền vững qua `PROJECTS_PATH`. Tách thao tác tạo metadata riêng tư và thêm kiểm thử ghi một lần.
- [x] Thêm `tools.host_smoke` thử SQLite, dựng clip, đo chất lượng và phục hồi trên dữ liệu tạm. Đã chạy trên Windows.
- [x] Thêm lựa chọn đường dẫn môi trường, font và khóa tiến trình theo hệ điều hành. Có lệnh sao lưu, phục hồi thử vào thư mục mới và kiểm tra toàn vẹn.
- [ ] Thử worker Linux trên môi trường tách biệt. Xử lý đường dẫn Python, font, khóa tiến trình, FFmpeg, cache model và tương thích CPU. Đo RAM, ổ đĩa, thời gian và chi phí một video trước khi chọn hạ tầng.
- [ ] Thiết kế lưu trữ và backup độc lập với máy phát triển. Kiểm tra phục hồi worker, job và bản duyệt sau khi mất tiến trình. Dừng an toàn nếu thiếu quota, xác thực hoặc nơi lưu.
- [ ] Nghiệm thu trên cloud khi máy cá nhân tắt, từ tiếp nhận lệnh đến xem và duyệt kết quả. Mô phỏng bước đăng cho tới khi có xác nhận thật.

**Hoãn PostgreSQL** cho tới khi có quyết định riêng. Không bắt buộc cài đặt hoặc chuyển dữ liệu trong Sprint 8.5. Chưa chốt nhà cung cấp cloud, không tự bật dịch vụ trả phí.

## Giai đoạn tiếp theo · Sprint 9–17

Các mục dưới đây là kế hoạch. Giữ luồng Discord hiện có trong khi bổ sung web. Từ Sprint 9, mỗi kết quả mới cần xác định được agent tạo ra nó, lần chạy và phiên bản để dashboard có thể tổng hợp mà vẫn phân tách dữ liệu.

## Sprint 9 · AI đánh giá video

[Hướng dẫn đánh giá và khôi phục](docs/SPRINT_9_REVIEW.md)

- [x] Trích ba khung hình cho mỗi shot tư liệu được lấy mẫu (tối đa 12 shot), đối chiếu lời thoại và SRT bằng CLIP đa ngôn ngữ cục bộ.
- [x] Báo lỗi theo mốc thời gian, tách điểm kỹ thuật khỏi nhận xét về nội dung và thẩm mỹ.
- [x] Thử tối đa hai bản sửa, so sánh trước và sau, giữ bản gốc để admin khôi phục khi chờ duyệt.
- [x] Xuất phản hồi từng cảnh và từng cảnh báo, kiểm tra phiếu theo phiên bản.
- [x] Phát hiện cụm khựng và thay đổi nhịp trong shot. Thêm xem chậm tại cảnh báo và kiểm tra CLIP riêng cho đồ họa. Thử offline trên hai bản dựng 04:06 và 05:00.
- [ ] Đối chiếu nhận xét AI với đánh giá của người xem thử trên 3–5 video hoàn chỉnh.

## Sprint 10 · Nghiên cứu và kiểm chứng

- [ ] Hoàn thành phần còn mở của Sprint 2.8 về nguồn độc lập, ngày xuất bản và đối chiếu nhận định đa ngôn ngữ.
- [x] Hiển thị bằng chứng theo từng nhận định, đánh dấu mâu thuẫn và thông tin chưa xác minh.
- [x] Thử kho kiến thức cục bộ có tìm kiếm ngữ nghĩa, lưu nguồn và thời hạn kiểm tra lại.

Đã có cảnh báo trùng tác giả, nhà xuất bản, đoạn trích và một số mẫu Việt–Anh.
Đã thử ghép câu diễn giải Việt–Anh với trích dẫn bằng mô hình cục bộ tùy chọn.
Đã đo 36 câu tổng hợp trên 12 chủ đề bằng tools.benchmark_review.
Còn mở việc xác minh độc lập ngoài metadata, đánh giá uy tín và giảm gợi ý
ngoài chủ đề (3/4 câu đối chứng ở bộ bổ sung). Giữ tính năng mặc định tắt.
Xem hướng dẫn thử nghiệm trong README.

## Sprint 11 · Kịch bản và cách kể chuyện

- [x] Thêm mẫu kịch bản theo thể loại, chọn cách mở đầu, ví dụ xuyên suốt và kết thúc.
- [ ] So sánh các phương án trong ngân sách, phát hiện lặp ý và câu văn máy móc.
- [x] Dùng thời lượng giọng thật để đề xuất sửa các đoạn lệch nhịp, giữ bước duyệt kịch bản.

Đã nối kiểm tra lặp câu và một số mẫu lời dẫn vào vòng chấm điểm hiện có.
Báo cáo so sánh các vòng đã lưu và gợi ý cặp câu có thể lặp ý khi đổi trật tự
hoặc dùng từ gần nghĩa. MiniLM bổ sung cảnh báo cho câu ít trùng từ, chỉ dành cho người duyệt.
Kiểm định tăng từ 8 lên 11/20 cặp diễn đạt lại trên bộ cũ, đạt 3/8 trên bộ mới. Còn cần tăng độ bao phủ
và kiểm tra trên kịch bản thực. Việc đánh giá dụng ý kể chuyện vẫn cần người duyệt.
Gợi ý thời lượng hiện nằm ở thông báo duyệt audio thủ công.

Điều kiện nghiệm thu lặp ý là recall ≥95%. Đặt thêm precision ≥95% để
tránh gắn cờ hàng loạt. Bộ cuối 20 nhóm tổng hợp chưa đạt, MiniLM phát hiện
12/20, sai 2. MiniLM + NLI phát hiện 15/20, sai 6. Giữ NLI ở chế độ thử
nghiệm. Xem README để chạy lại. Cần kiểm chứng trên kịch bản được gán nhãn
độc lập trước khi kết luận về chất lượng thực tế.

## Sprint 12 · Nâng cấp Visual Director

- [ ] Chọn giữa footage, ảnh, sơ đồ, biểu đồ và hoạt họa theo từng ý trong lời thoại.
- [ ] Thử sinh ảnh cục bộ tùy chọn và giữ phong cách nhất quán giữa các cảnh.
- [ ] Theo dõi quyền sử dụng và lịch sử dùng tư liệu giữa các video, đề xuất thay cảnh trùng hoặc sai ngữ cảnh.

## Sprint 13 · Giọng đọc và âm thanh

- [ ] Thêm từ điển phát âm, xử lý tên riêng, số, thuật ngữ và khoảng nghỉ tiếng Việt.
- [ ] Dùng Whisper đối chiếu lời đọc, tạo lại câu bị sai và kiểm tra đồng bộ sau khi ghép.
- [ ] Kiểm tra độ lớn âm thanh, méo tiếng và tự giảm nhạc nền khi có lời thoại.

## Sprint 14 · Học từ phản hồi

- [ ] Chuyển phản hồi tự do thành đề xuất chỉnh sửa có ví dụ trước và sau.
- [ ] Admin duyệt, sửa hoặc thu hồi bài học theo agent và kênh. Không tự áp dụng sang agent khác.
- [ ] Ghi lại bài học đã dùng trong từng phiên bản và đo tỷ lệ lỗi tái diễn.

## Sprint 15 · Phát triển kênh YouTube

- [ ] So sánh CTR và tỷ lệ giữ chân theo chủ đề, độ dài và tuổi video. Nêu rõ dữ liệu thiếu.
- [ ] Xác định đoạn mất người xem khi có dữ liệu, đề xuất thử tiêu đề, thumbnail hoặc cách mở đầu mới.
- [ ] Đề xuất lịch nội dung và chủ đề tiếp theo, kiểm tra trùng lặp trước khi admin duyệt.

## Sprint 16 · Web dashboard quản lý nhiều agent

[Kế hoạch chi tiết, ma trận quyền và tiêu chí nghiệm thu](docs/SPRINT_16_DASHBOARD.md)

### 16A · Tài khoản và quyền truy cập

- [ ] Đăng nhập, đăng xuất, hết hạn và thu hồi phiên. Người chưa đăng nhập không xem được kết quả.
- [ ] Cấp Viewer hoặc Admin theo từng agent. Kiểm tra quyền tại API và khi mở file trực tiếp.

### 16B · Danh mục agent và kết quả

- [ ] Đăng ký nhiều agent, mô tả các thao tác và loại kết quả từng agent hỗ trợ. Tích hợp YouTube Channel Agent đầu tiên.
- [ ] Trang tổng quan và trang riêng từng agent. Viewer tìm, lọc và mở kết quả admin đã chia sẻ.
- [ ] Admin chọn phiên bản chia sẻ hoặc thu hồi. Bản nháp và phiên bản mới mặc định chỉ admin thấy.

### 16C · Vận hành dành cho admin

- [ ] Tạo, sửa, chạy, tạm dừng, tiếp tục và thử lại tác vụ theo khả năng của agent.
- [ ] Duyệt hoặc yêu cầu sửa theo phiên bản, điều chỉnh cấu hình và xem lịch sử thao tác.
- [ ] Web và Discord dùng chung nghiệp vụ. Chặn lệnh trùng, duyệt bản cũ và giữ xác nhận riêng khi xuất bản.

### 16D · Nghiệm thu nhiều agent

- [ ] Chạy YouTube Channel Agent cùng một agent mẫu xuất báo cáo văn bản, không phụ thuộc quy trình video.
- [ ] Kiểm thử chéo vai trò, agent, phiên và đường dẫn file. Thu hồi quyền phải có hiệu lực với phiên đang mở.
- [ ] Kiểm tra khi một agent mất kết nối, các agent còn lại và Discord vẫn vận hành.

## Sprint 17 · Vận hành và độ tin cậy

- [x] Thêm setup.ps1, doctor.ps1 và start.ps1 cho Windows, kiểm tra môi trường sau khi pull.
- [ ] Giới hạn số tác vụ đồng thời, CPU, GPU, RAM và ngân sách API theo agent.
- [ ] Phân phối tác vụ giữa nhiều máy, khôi phục sau khi worker ngắt và chống thực thi trùng.
- [ ] Tự động sao lưu, thử khôi phục, cảnh báo dung lượng và dọn file trung gian theo chính sách lưu giữ.
- [ ] Theo dõi sức khỏe, chi phí và lỗi theo agent trên dashboard, có phương án quay lại phiên bản trước.

## Nghiệm thu thực tế
- [x] Kiểm tra FFprobe và SRT trên video dài 5 phút, dữ liệu thử riêng.
- [ ] Duyệt thủ công quyền ảnh, lời thoại và phụ đề trong Discord thật
- [ ] Kiểm tra OAuth, tải riêng tư và Analytics khi được phép, không tự đăng công khai

## Quy tắc xuyên suốt
- [ ] Mỗi sprint kiểm thử ngoại tuyến, xác nhận tương thích và cách quay lại phiên bản trước.
- [ ] Trước mỗi lần chạy thật kiểm tra quyền, ngân sách và điểm dừng cần người duyệt.
- [ ] Mỗi tích hợp mới phải có phương án không bắt buộc trả phí. Khóa bí mật không vào log, checkpoint hoặc kho mã.



## Discord Assisted

- [x] Bảng trạng thái và nút theo phiên bản cho task mới. Giữ luồng thủ công và cổng duyệt script.
- [x] Sau duyệt, tự kiểm tra WAV, chuẩn bị hình, render, kiểm tra kỹ thuật, thumbnail và SEO. Có lưu bước vào SQLite.
- [x] Duyệt cục bộ hoặc tải riêng tư theo xác nhận kênh và đối tượng. Kiểm tra HD bằng truy vấn chỉ đọc.
- [ ] Nghiệm thu luồng mới trên Discord thật và thử YouTube riêng tư sau khi admin cho phép.
- [ ] Đánh giá sửa theo phản hồi tự do ngoài các thao tác sửa cảnh có cấu trúc.
