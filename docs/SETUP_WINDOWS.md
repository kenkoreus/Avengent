# AVENGENT sau khi clone hoặc pull Git

Dùng PowerShell tại thư mục có `main.py`. Git bỏ qua `.venv/` và `.venv-*/` vì chúng chứa đường dẫn Python của máy cài đặt và thư viện nhị phân. Tạo lại chúng trên máy mới. Khi pull trên máy cũ, giữ nguyên các môi trường còn chạy tốt. Không cần kích hoạt từng môi trường.

| Môi trường | Tính năng | Khi nào cần |
|---|---|---|
| `.venv` | Discord, LangGraph, SQLite, dựng và điều phối | Luôn cần |
| `.venv-tts` | VieNeu v3 Turbo, mặc định Xuân Vĩnh | Khi tạo giọng đọc |
| `.venv-vision` | CLIP, đối chiếu lời thoại, chấm thẩm mỹ | Tùy chọn, thiếu thì xếp hạng bằng văn bản |
| `.venv-align` | Whisper CPU căn thời điểm từng từ | Tùy chọn, phụ đề cơ bản vẫn hoạt động |

Giữ đúng tên thư mục bên trên. Bot gọi trực tiếp từng `Scripts\python.exe`. Muốn tái tạo đầy đủ tính năng của máy phát triển, làm cả bốn phần.

## 1. Chọn cách bắt đầu

**Máy mới.** Cài Git và Python 3.12 x64 có Python Launcher. Clone nhánh `main`, thay đường dẫn bằng URL repository của bạn. Nếu đã clone, chỉ cần mở PowerShell ở thư mục dự án.

```powershell
$repo = Read-Host 'URL Git cua AVENGENT'
git clone --branch main $repo AVENGENT
Set-Location .\AVENGENT
py -3.12 --version
```

**Máy đang dùng.** Dừng bot bằng Ctrl+C và chờ tiến trình kết thúc. Sao lưu riêng `.env`, `credentials/`, `data/projects/`, database và checkpoint cùng các file `-wal`, `-shm` nếu có. Giữ bản sao ngoài Git, bảo vệ như mật khẩu.

```powershell
git status -sb
git worktree list
```

Chỉ chạy lệnh dưới đây tại worktree đang ở `main` và sạch. Nếu đang ở `integration/vieneu-video` sau squash, không pull `main` vào nhánh đó theo thói quen. Dùng worktree `main` hiện có hoặc clone mới. Mỗi worktree có thư mục cấu hình và dữ liệu riêng. Không khởi động hai bot cùng token.

```powershell
git pull --ff-only origin main
```

Nếu Git báo xung đột hoặc lịch sử phân nhánh, dừng để kiểm tra. Không dùng `git reset --hard` hoặc `git clean -fdx` để cập nhật. Lệnh clean có thể xóa cả dữ liệu bị Git bỏ qua.

**Sau mỗi lần pull**, chạy phần 2 và 6. Chạy lại phần cài đặt tương ứng ở 3–5 nếu vừa bật tính năng, đổi phiên bản thư viện hoặc kiểm tra báo thiếu. Không phải tải lại model khi đã có đúng phiên bản.

## 2. Môi trường chính và cấu hình

Chạy từng khối, dừng nếu có lỗi cài đặt. Nếu môi trường cũ dùng sai phiên bản Python hoặc đã di chuyển thư mục, đổi tên môi trường đó để dự phòng rồi tạo lại.

```powershell
if (!(Test-Path .\.venv\Scripts\python.exe)) { py -3.12 -m venv .venv }
.\.venv\Scripts\python.exe --version
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
if (!(Test-Path .env)) { Copy-Item .env.example .env }
```

Nếu tham gia phát triển, dùng thêm `.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt` để cài Ruff.

Trên máy cũ, dùng lệnh sau để liệt kê **tên biến** mới cần xem xét. Lệnh không hiển thị giá trị và không sửa `.env`. Biến tùy chọn có thể để trống.

```powershell
.\.venv\Scripts\python.exe -B -c "from dotenv import dotenv_values as read; print(sorted(read('.env.example').keys() - read('.env').keys()))"
```

- Điền `DISCORD_BOT_TOKEN`, `DISCORD_GUILD_ID`, `DISCORD_ADMIN_ID` trong `.env`. Xem [quyền Discord](../README.md#windows-11-setup). Giữ `WORKFLOW_ENGINE=langgraph` cho tác vụ mới.
- Với máy mới chưa xác minh Gemini, giữ `AI_ENABLED=false`. Khi cần AI, làm theo [Gemini Free setup](../README.md#gemini-free-setup) để cấu hình API key, model và Google ADC của tài khoản Windows chạy bot. Sau khi cấu hình và bật AI, chạy `.\.venv\Scripts\python.exe -m tools.check_gemini --check-only`. Nếu không xác minh được billing, giữ AI tắt. Không liên kết tài khoản thanh toán.
- Nếu dùng Pixabay, đặt `STOCK_VIDEO_PROVIDER=pixabay` và điền `PIXABAY_API_KEY`. YouTube cần cấu hình OAuth riêng, chỉ đăng nhập khi cần. Không đưa token hay thông tin đăng nhập vào Git.
- Nếu chuyển máy và muốn tiếp tục tác vụ, khôi phục dữ liệu **trước lần chạy đầu**. Kiểm tra `DATABASE_PATH` nếu đã đặt. Mặc định bot ưu tiên `avengent.sqlite3` ở thư mục gốc nếu có, nếu thiếu sẽ dùng `data/avengent.sqlite3`. Khôi phục cả checkpoint tương ứng (`avengent.sqlite3.checkpoints.sqlite3` hoặc `data/checkpoints.sqlite3`) và các thư mục dự án. Kiểm tra lại mọi đường dẫn tuyệt đối.

## 3. Âm thanh và dựng video

Cài FFmpeg cho Windows có `ffmpeg.exe`, `ffprobe.exe`, bộ mã hóa `libx264`, AAC và bộ lọc phụ đề `libass`. Thêm thư mục chứa hai tệp vào PATH rồi mở lại PowerShell, hoặc giải nén theo cấu trúc `data/bin/<tên-bản>/bin/ffmpeg.exe` và đặt `ffprobe.exe` cùng chỗ. Phần 6 kiểm tra bằng chính hàm tìm chương trình của bot.

```powershell
if (!(Test-Path .\.venv-tts\Scripts\python.exe)) { py -3.12 -m venv .venv-tts }
.\.venv-tts\Scripts\python.exe -m pip install -r requirements-tts.txt
.\.venv\Scripts\python.exe -B test_tts.py
```

Lần đầu cần mạng để VieNeu tải model. Chạy bằng cùng tài khoản Windows sẽ chạy bot để dùng chung cache. Mở `data/vieneu_demo.wav` nghe thử. Lệnh thử ghi lại file mẫu này.

## 4. Chấm hình ảnh và video bằng CPU

```powershell
if (!(Test-Path .\.venv-vision\Scripts\python.exe)) { py -3.12 -m venv .venv-vision }
.\.venv-vision\Scripts\python.exe -m pip install -r requirements-vision.txt
.\.venv\Scripts\python.exe -B -m tools.setup_vision
.\.venv\Scripts\python.exe -B -m tools.setup_multilingual
.\.venv\Scripts\python.exe -B -m tools.setup_aesthetic
```

Ba lệnh cuối tải và kiểm tra model trong `data/models/clip-b32/`. Chạy chúng bằng môi trường chính. Tiến trình chấm ảnh dùng `.venv-vision`.

## 5. Căn phụ đề theo từ bằng CPU

```powershell
if (!(Test-Path .\.venv-align\Scripts\python.exe)) { py -3.12 -m venv .venv-align }
.\.venv-align\Scripts\python.exe -m pip install --index-url https://download.pytorch.org/whl/cpu torch==2.8.0
.\.venv-align\Scripts\python.exe -m pip install -r requirements-align.txt
.\.venv-align\Scripts\python.exe -c "import whisper; whisper._download(whisper._MODELS['base'],'data/models/align',False); print('checksum OK')"
```

Cài Torch CPU trước để pip sử dụng đúng bản. File cần có sau khi tải là `data/models/align/base.pt`.

## 6. Kiểm tra trước khi kết nối Discord

```powershell
foreach ($name in @('.venv','.venv-tts','.venv-vision','.venv-align')) {
    $exe = ".\$name\Scripts\python.exe"
    Write-Host $name
    if (Test-Path $exe) { & $exe --version; & $exe -m pip check }
    else { Write-Host 'Chua cai' }
}
.\.venv\Scripts\python.exe -B -c "from agents.production.editor import binary; print(binary('ffmpeg'), binary('ffprobe'))"
.\.venv\Scripts\python.exe -B -c "from services.media import vision as v; print('CLIP',v.available(),'Multilingual',v.multilingual(),'LAION',v.aesthetic_available())"
Test-Path .\data\models\align\base.pt
.\.venv\Scripts\python.exe -B -m unittest discover
```

Với cấu hình đầy đủ, cả bốn môi trường dùng Python 3.12, `pip check` không báo xung đột, hai chương trình FFmpeg được tìm thấy và các kiểm tra model trả về `True`. Các bước kiểm tra model chỉ kiểm tra tài nguyên sẵn có. Để thử dựng thật sau khi cài giọng và FFmpeg, chạy `.\.venv\Scripts\python.exe -B -m tools.demo_director`. Kết quả nằm trong `reports/demo-director/`. Các demo dùng footage NASA hoặc Pixabay cũ cần khôi phục nguồn riêng vì Git bỏ qua toàn bộ `reports/`.

## 7. Chạy khi sẵn sàng

```powershell
.\.venv\Scripts\python.exe main.py
```

Chờ sự kiện `ready` rồi thử `/status` trong Discord. Bot có thể tiếp tục tác vụ đang chờ trong database. Không dùng lệnh này chỉ để kiểm tra cài đặt.
