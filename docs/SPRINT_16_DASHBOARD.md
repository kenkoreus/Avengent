# Sprint 16 · Web dashboard quản lý nhiều agent

**Trạng thái** — Kế hoạch triển khai trong [ROADMAP.md](../ROADMAP.md#sprint-16--web-dashboard-quản-lý-nhiều-agent).

Một tài khoản có thể theo dõi kết quả của nhiều agent trên cùng website. AVENGENT là nền tảng. YouTube Channel Agent là agent đầu tiên. Quyền Admin trên một agent không tự cấp quyền quản trị nền tảng hay các agent khác. Khi thêm agent tạo báo cáo, người vận hành vẫn dùng chung trang đăng nhập, danh mục, tìm kiếm và lịch sử. Chỉ phần hiển thị kết quả và các thao tác chuyên biệt thay đổi.

## 1. Người dùng nhìn thấy gì?

**Viewer** vào trang Hoạt động của agent. Hiển thị công việc đang thực hiện, việc đã hoàn thành và bước dự kiến tiếp theo. Không hiển thị thư viện video, liên kết tải, nội dung nháp hay thao tác duyệt trên trang này. Cần phân biệt dữ liệu mẫu với trạng thái thực tế và thời điểm cập nhật.

**Admin** có thêm trang Vận hành cho các agent mình quản lý. Trang này hiển thị hàng đợi, tác vụ đang chạy, yêu cầu chờ duyệt và lỗi cần xử lý. Khi mở một tác vụ, admin có thể so sánh phiên bản, sửa nội dung và chọn chính xác bản nào người xem được thấy.

Ví dụ, Linh là Admin của YouTube Channel Agent và Viewer của agent Báo cáo. Linh có thể yêu cầu dựng lại cảnh của YouTube Channel Agent. Khi chuyển sang Báo cáo, Linh xem tổng quan hoạt động. API nội bộ vẫn giới hạn việc tải theo phiên bản được chia sẻ.

## 2. Quyền theo từng agent

Mặc định đề xuất cho bản đầu là đăng nhập bắt buộc, tác vụ mới ở chế độ riêng tư và tài khoản mới chưa có quyền trên agent nào. Mỗi cặp tài khoản và agent có tối đa một vai trò. Người ngoài phạm vi không thấy cả tên agent, số lượng kết quả hay gợi ý tìm kiếm của agent đó.

| Thao tác | Chưa đăng nhập hoặc chưa được cấp quyền | Viewer | Admin |
|---|---|---|---|
| Xem kết quả được chia sẻ trong dashboard | Không | Có | Có |
| Xem bản nháp, lịch sử chạy, lỗi và chi phí | Không | Không | Có |
| Tạo, sửa, chạy, dừng hoặc thử lại tác vụ | Không | Không | Có |
| Sửa cấu hình nghiệp vụ, duyệt hoặc yêu cầu sửa | Không | Không | Có |
| Chia sẻ hoặc thu hồi một phiên bản | Không | Không | Có |
| Xuất bản ra dịch vụ ngoài | Không | Không | Có, sau xác nhận riêng |
| Xem khóa API hoặc token gốc | Không | Không | Không |

Quyền Admin của một agent không cấp quyền quản trị toàn hệ thống. Bản đầu dùng công cụ quản trị cục bộ cho chủ hệ thống để tạo admin đầu tiên, đăng ký agent và cấp hoặc thu hồi vai trò. Người dùng không tự nâng quyền. Việc liên kết danh tính Discord với tài khoản web cần được xác minh rõ ràng.

## 3. Các màn hình

| Trang | Nội dung | Quyền |
|---|---|---|
| Đăng nhập | Đăng nhập, đăng xuất, quản lý phiên | Mọi người |
| Tổng quan | Agent được cấp quyền, đang làm gì, đã làm gì, sắp làm gì | Viewer và Admin |
| Kết quả | Danh sách, tìm kiếm, xem chi tiết và tệp được chia sẻ | Admin |
| Vận hành | Hàng đợi, tiến độ, lỗi, chi phí và thao tác được hỗ trợ | Admin |
| Duyệt | So sánh phiên bản, ghi phản hồi, duyệt, chia sẻ, thu hồi | Admin |
| Cấu hình | Tham số được phép chỉnh sửa và lịch sử thay đổi | Admin |

Với YouTube Channel Agent, trang Duyệt có trình phát video, phụ đề và ghi chú theo mốc thời gian. Agent văn bản có trình đọc báo cáo. Các tính năng như YouTube, Voice Studio và timeline chỉ xuất hiện khi agent hỗ trợ.

## 4. Kiến trúc đề xuất

Bản hiện tại có [API nội bộ bằng aiohttp](OPERATIONS_API.md) với token theo agent. Admin đã có thể chia sẻ đúng phiên bản trong danh mục. Dashboard trình duyệt và cơ chế đăng nhập web còn trong kế hoạch.

Giữ FastAPI và React làm lựa chọn ban đầu. FastAPI kiểm tra phiên và quyền trước khi đọc dữ liệu hoặc chuyển lệnh đến bộ kết nối của agent. Worker tiếp tục xử lý tác vụ dài. Trang web đọc tiến độ từ trạng thái đã lưu để người dùng có thể đóng tab và quay lại.

| Dữ liệu dùng chung | Vai trò |
|---|---|
| Tài khoản, phiên, quyền theo agent | Xác thực người dùng và phạm vi truy cập |
| Danh mục agent | Mã ổn định, tên, loại, trạng thái kết nối và thao tác hỗ trợ |
| Tác vụ và lần chạy | Agent sở hữu, mã tác vụ gốc, phiên bản, trạng thái và thời gian |
| Kết quả và tệp | Loại nội dung, phiên bản, vị trí lưu nội bộ, trạng thái chia sẻ |
| Nhật ký quản trị | Người thao tác, agent, tác vụ, hành động, thời gian và kết quả |

- Dùng mã agent cùng mã tài nguyên khi tra cứu. Hai agent có thể dùng trùng mã tác vụ gốc.
- Bộ kết nối YouTube Channel Agent và Discord gọi chung lớp nghiệp vụ của agent. Web không tự ghi trạng thái vào bảng nội bộ của pipeline. Tác vụ cũ giữ nguyên ID và mặc định riêng tư.
- Mỗi bộ kết nối khai báo cách lấy kết quả, xem trạng thái và thực thi các thao tác hỗ trợ. API từ chối thao tác không được khai báo, kể cả khi admin tự gửi yêu cầu.
- Có thể triển khai trên một máy cloud trước. Production phải hoạt động khi máy phát triển đã tắt. Khi chuyển sang nhiều worker ở Sprint 17, giữ nguyên hợp đồng giữa dashboard và bộ kết nối.

## 5. Đăng nhập, chia sẻ và vận hành

1. Đề xuất dùng OpenID Connect cho đăng nhập web với cấu hình riêng, tách khỏi OAuth quản lý YouTube. Phiên được lưu phía máy chủ, có hạn dùng và có thể thu hồi. Dùng HTTPS khi triển khai, cookie HttpOnly, Secure, SameSite và bảo vệ yêu cầu thay đổi dữ liệu khỏi CSRF.
2. Kiểm tra quyền ở từng yêu cầu, kể cả danh sách, số liệu tổng hợp, ảnh thu nhỏ, phụ đề và các lần đọc từng phần video. Không công khai thư mục dự án. Không trả đường dẫn máy chủ, token hay log thô cho Viewer.
3. Duyệt nội dung, chia sẻ trên dashboard và đăng lên YouTube là ba quyết định độc lập. Khi admin chia sẻ bản 1, bản 2 vẫn riêng tư cho tới khi được chọn. Thu hồi chặn lần truy cập tiếp theo, kể cả với liên kết cũ. Tệp đã tải về trước đó không thể thu hồi từ máy người xem.
4. Khi gửi lệnh, kiểm tra quyền, trạng thái và phiên bản hiện hành. Nếu Discord vừa duyệt cùng phiên bản, web thông báo trạng thái mới và không tạo thêm job. Ghi nhật ký cho thao tác quản trị, kể cả lần bị từ chối, không lưu bí mật.

## 6. Tiêu chí nghiệm thu

- [ ] Dùng hai agent có cùng mã tác vụ mẫu. Tìm kiếm, danh sách, bộ đếm và tệp không lẫn dữ liệu.
- [ ] Viewer không thể sửa, chạy, duyệt hay đăng bằng cách gọi API trực tiếp. Phiên hết hạn bị từ chối.
- [ ] Tài khoản vừa là Admin agent A vừa là Viewer agent B chỉ vận hành được A. Thu hồi quyền trên A không ảnh hưởng B.
- [ ] Chia sẻ một bản, tạo bản mới và thu hồi bản cũ. Kiểm tra cả liên kết video, phụ đề và thumbnail đã sao chép.
- [ ] Web và Discord cùng bấm duyệt chỉ tạo một lần thực thi. Chia sẻ nội bộ không tạo yêu cầu tải lên YouTube.
- [ ] Thêm agent báo cáo mẫu mà không phải sửa luồng đăng nhập, phân quyền hoặc danh sách kết quả chung.
- [ ] Tắt dashboard hoặc ngắt một bộ kết nối mà Discord và các agent còn lại vẫn hoạt động. Có thể triển khai lại web mà không mất tác vụ cũ.
