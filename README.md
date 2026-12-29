# AVENGENT Discord Command Center | Sprint 2.7.1

[Roadmap](ROADMAP.md) | [LangGraph setup and rollback](docs/LANGGRAPH.md) | [Kiến trúc và hướng dẫn phát triển](docs/ARCHITECTURE.md)

WORKFLOW_ENGINE defaults to langgraph for new AI tasks. Existing tasks retain their original engine. Both modes use the same business database and guarded generation steps.


AVENGENT researches a topic and drafts a reviewable YouTube brief. A single Discord admin controls intake and approval. The workflow ends at approval or rejection. There is no video production, upload or analytics.

## Windows 11 setup

Stop any running bot before switching versions. Keep a backup of the stopped SQLite database including any WAL files. Run from the project root with Python 3.12.

```powershell
Set-Location D:\ThinhNQ\Avengent
if (!(Test-Path .venv)) { py -3.12 -m venv .venv }
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
if (!(Test-Path .env)) { Copy-Item .env.example .env }
```

Keep your existing .env and database path. Add missing fields from .env.example locally. Set DISCORD_BOT_TOKEN, DISCORD_GUILD_ID and DISCORD_ADMIN_ID. Discord Developer Mode enables Copy ID. Install the bot with bot and applications.commands scopes. Grant View Channels, Send Messages, Embed Links, Attach Files and Read Message History in the private review channel. No Message Content Intent is needed. Do not share keys, the database, or local Google credentials.

AI_ENABLED defaults to false for existing installations. Manual /create-video, /submit-script (up to 1800 characters), /status, /queue, /retry-approval and persistent decisions remain available. Leave the bot offline while configuring it.

## Gemini Free setup

1. In [Google AI Studio](https://aistudio.google.com/apikey) create or select a dedicated project with **no attached billing account**. Verify Free status and availability in your region. Complete verification if required. Never enable billing or link a payment account. If setup asks for billing, stop and keep AI off.
2. Create a Gemini API key in that project and paste it only into GEMINI_API_KEY in .env. Restrict the key to the Gemini API. Pick a structured-output model listed as free for both text input and output on [Google pricing](https://ai.google.dev/gemini-api/docs/pricing). Set GEMINI_MODEL to its model ID without the models/ prefix. The template provides an example. Availability and quotas change.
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

## Workflow

- /create-video takes topic, optional instructions, references (up to three whitespace-separated public URLs), attachment (one UTF-8 .txt or .md up to 16 KiB), duration (1–15 minutes, default 3), and language (default Vietnamese). The command defers immediately. Research runs after the task is saved.
- The optional [MediaWiki search provider](https://www.mediawiki.org/wiki/API:Search) queries Vietnamese or English Wikipedia for up to two pages. It is a limited encyclopedia search. SEARCH_FAILED reports a search error independently of direct URL retrieval. Gemini does not perform Google Search Grounding. The retriever accepts public IPv4 HTTP or HTTPS on standard ports, checks resolved addresses and each redirect, and caps each page at two redirects, 10 seconds and 768,000 bytes by default. Crossref API requests get 15 seconds. Vietnamese and English Wikipedia HTML pages allow 3,072,000 bytes. Oversized pages are marked TOO_LARGE. Use direct UTF-8 pages. Paywalls, JavaScript rendering, binary files and compressed bodies are unsupported. Never supply credentials or signed links.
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

AI_DAILY_CALLS counts generation attempts across the database per Pacific calendar day. AI_TASK_CALLS includes retries and revisions over the task lifetime. The defaults are 10 and 6. AI_RETRIES defaults to one retry per phase. Automatic improvement retries connection failures and HTTP 500, 502, 503 and 504 within the same round. Delays start at 10 seconds and double. Invalid improvement responses and ambiguous post-send timeouts retain the best draft without replay. AI_INPUT_TOKENS defaults to a conservative 32,000 UTF-8 byte estimate including schema and overhead. AI_OUTPUT_TOKENS defaults to 6,000 provider tokens. Large inputs or revisions can exceed limits. Usage and error categories are recorded without raw provider errors or prompts. Keep JSON logs and SQLite files private.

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

## Local Vietnamese narration

Install the optional voice engine from the project root.

```powershell
.\.venv\Scripts\python.exe -m pip install piper-tts==1.9.3
.\.venv\Scripts\python.exe -m piper.download_voices --download-dir data/models vi_VN-vais1000-medium
.\.venv\Scripts\python.exe -B test_tts.py
```

Restart the bot to initialize voice_reviews and sync /voice. Only the configured
guild admin can use it. Approve the script first. Supply task_id with every action.

- generate creates a draft from scene narration or a single manual script.
- preview retrieves the latest revision. Set scene to a one-based number for a smaller file.
- redo requires scene and the current revision. Only that scene is synthesized again.
- approve requires the current revision and applies to the whole recording.
- To regenerate the entire recording, use generate with the current revision.

New recordings require fresh approval. The script status stays SCRIPT_APPROVED.
Files remain under data/projects/<task_id>/audio/v<version>/<revision>/.
timeline.json contains start and end times in seconds. Old revisions remain on disk.
Verify the voice license before publishing.

## Illustrations with /visual

Set WIKI_CONTACT in .env and restart the bot. Only the configured guild admin
can use this command. Supply task_id with each action after approving /voice.

- plan exports storyboard.json. Each scene starts and ends at the actual audio
  boundaries. Visual suggestions separated by | share the scene time equally.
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

1. After voice approval, run /visual action:auto with task_id. This sends the first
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
5. A pending state prevents replay after uncertain outcomes. Check Studio and
   reconcile the SQLite record before retrying. One upload per task. Local status
   does not poll Studio. Google may restrict uploads to private for unaudited projects.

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
- To roll back, restore the previous code and restart. The extra tables are
  additive and can remain in SQLite. No background sync or publishing runs.
