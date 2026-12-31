# AVENGENT sau khi clone hoặc pull Git

Dùng PowerShell tại thư mục có `main.py`. Git bỏ qua `.venv/` và `.venv-*/` vì chúng chứa đường dẫn Python của máy cài đặt và thư viện nhị phân. Tạo lại chúng trên máy mới. Khi pull trên máy cũ, giữ nguyên các môi trường còn chạy tốt. Không cần kích hoạt từng môi trường.

| Môi trường | Tính năng | Khi nào cần |
|---|---|---|
| `.venv` | Discord, LangGraph, SQLite, dựng và điều phối | Luôn cần |
| `.venv-tts` | VieNeu v3 Turbo, mặc định Xuân Vĩnh | Khi tạo giọng đọc |
| `.venv-vision` | CLIP, đối chiếu lời thoại, chấm thẩm mỹ | Tùy chọn, thiếu thì xếp hạng bằng văn bản |
| `.venv-align` | Whisper CPU căn thời điểm từng từ | Tùy chọn, phụ đề cơ bản vẫn hoạt động |

Giữ đúng tên thư mục bên trên. Bot gọi trực tiếp từng `Scripts\python.exe`. Muốn tái tạo đầy đủ tính năng của máy phát triển, làm cả bốn phần.

<a id="phan-loai"></a>
## Những tệp nào cần giữ?

| Nhóm | Vị trí | Sau khi pull |
|---|---|---|
| Mã nguồn và tài nguyên | main.py, bot.py, các package Python, tệp SQL, HTML, CSS, assets/brand, tools/, tests/ | Git cung cấp. Giữ nguyên cấu trúc thư mục. |
| Công cụ cài đặt | setup.ps1, doctor.ps1, start.ps1, requirements*.txt, pyproject.toml, .env.example | Git cung cấp. requirements-dev.txt bao gồm môi trường chính. |
| Cấu hình riêng | .env, credentials/, thông tin đăng nhập Google ADC của tài khoản chạy worker | Giữ bản riêng an toàn. Thiết lập lại ADC trên máy mới nếu bật AI. Không đẩy lên Git. |
| Dữ liệu đang chạy | Database theo DATABASE_PATH, checkpoint, WAL/SHM, data/projects/, kho artifact đã cấu hình | Sao lưu đồng bộ sau khi dừng bot và worker. Kiểm tra đúng đường dẫn trước khi chạy lại. |
| Thư viện và model | .venv*, data/bin/, data/models/, cache VieNeu của tài khoản Windows | Tạo lại bằng setup.ps1. Giữ trên máy đang chạy để tránh tải lại. |
| Báo cáo và bản sao | reports/, backups/, logs/ | Không nằm trong Git. Giữ báo cáo cần đối chiếu và bản sao cần phục hồi. Kiểm tra git worktree list trước khi dọn backups/. |

### Cập nhật nhanh trên máy có sẵn

1. Dừng các tiến trình ghi dữ liệu. Sao lưu và cập nhật nhánh theo phần 1.
2. Nếu thư viện hoặc model thay đổi, chạy setup.ps1. Đối chiếu tên biến thiếu bằng doctor.ps1 rồi bổ sung vào .env hiện tại. Không sao chép đè tệp này.
3. Nếu chỉ thiếu MiniLM và đã có .venv-vision, chạy lệnh đầu dưới đây. Hai lệnh còn lại kiểm tra máy mà không kết nối Discord.

```powershell
.\.venv\Scripts\python.exe -B -m tools.setup_story
.\doctor.ps1
.\start.ps1 -CheckOnly
```

IDEA_REVIEW mặc định bật cho bản nháp mới. SEMANTIC_REVIEW mặc định tắt và điều khiển phần đối chiếu trích dẫn riêng. NLI chỉ dùng để thử nghiệm, có hướng dẫn trong README. Để tạo lại báo cáo mẫu kiểm định, chạy lệnh sau. Mã thoát 1 nghĩa là chưa đạt ngưỡng 95% nếu lệnh đã in kết quả đánh giá.

```powershell
.\.venv\Scripts\python.exe -B -m tools.story_acceptance --report
```

## Công cụ vận hành

Dừng bot và sao lưu theo phần 1 trước khi nâng cấp. Cài Python 3.12 x64 kèm Python Launcher trên máy mới. Mở PowerShell tại thư mục có `main.py`. Các script tự tìm thư mục dự án theo vị trí của chúng. Dùng cùng tài khoản Windows khi cài đặt và chạy bot để dùng chung cache VieNeu.

```powershell
.\setup.ps1
.\doctor.ps1
.\start.ps1 -CheckOnly
```

Nếu PowerShell chặn script cục bộ, gọi từng tệp với chính sách chỉ áp dụng cho tiến trình đó. Không cần thay đổi chính sách toàn máy.

```powershell
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File .\setup.ps1
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File .\doctor.ps1 -Online -Strict
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File .\start.ps1 -CheckOnly
```

### Cài đặt

`setup.ps1` tạo môi trường còn thiếu, đồng bộ bốn bộ thư viện gồm Ruff và Torch CPU, kiểm tra phụ thuộc và chỉ sao chép `.env.example` nếu chưa có `.env`. Script giữ cấu hình và OAuth hiện có. Nó không lấy dữ liệu máy khác, không đăng nhập OAuth và không khởi động bot.

Nếu thiếu FFmpeg hoặc FFprobe, script tải bản Windows Essentials 9.1 từ Gyan, đối chiếu SHA-256 và đặt chương trình vào `data/bin`. Nếu nguồn tải thay đổi, làm theo phần 3. Script cũng chuẩn bị CLIP, đa ngôn ngữ, LAION, MiniLM cho đối chiếu lặp ý, Whisper Base và tạo mẫu VieNeu trong thư mục tạm. Lần đầu cần mạng, dung lượng đĩa và thời gian tải model.

- `-SkipModels` bỏ qua phần tải và thử model, vẫn cài thư viện.
- `-SkipFFmpeg` bỏ qua cài đặt và kiểm tra FFmpeg.
- Nếu môi trường đã có sai phiên bản Python, giữ bản sao rồi tạo lại theo phần 2.

### Kiểm tra và chạy

`doctor.ps1` mặc định hoạt động ngoại tuyến. Script kiểm tra các môi trường, tổng hợp giọng thử, kiểm tra model, bộ mã hóa, cấu hình bot, sự hiện diện của file OAuth và thực hiện SQLite quick_check chỉ đọc. Database mới chưa tạo được ghi nhận ở mức INFO.

- `-Online` kiểm tra quyền đọc máy chủ Discord, billing Gemini nếu bật AI và quyền đọc YouTube, Analytics. Không sinh kịch bản hay tải video lên.
- `-Tests` chạy thêm `unittest discover`. Bài test render có thể mất vài phút.
- `-Strict` coi cả cảnh báo là lỗi, kể cả thiếu model hay OAuth tùy chọn. Kiểm tra `$LASTEXITCODE` sau khi chạy. Mã 0 là thành công.

`start.ps1 -CheckOnly` kiểm tra cấu hình, khởi tạo bot và kiểm tra database chính mà không kết nối Discord. Chạy `.\start.ps1` để khởi động thật. Khi PowerShell giới hạn script, dùng dòng cuối của ví dụ trên và bỏ `-CheckOnly`. Nhấn Ctrl+C để dừng. Khóa ngăn hai phiên `start.ps1` trong cùng thư mục. Không chạy đồng thời với `python main.py` hay bot khác dùng cùng token.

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
