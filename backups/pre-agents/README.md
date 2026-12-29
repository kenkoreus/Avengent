# AVENGENT Discord Command Center | Sprint 2.7.1

[Roadmap](ROADMAP.md) | [LangGraph setup and rollback](docs/LANGGRAPH.md) | [Kiến trúc và hướng dẫn phát triển](docs/ARCHITECTURE.md)

WORKFLOW_ENGINE defaults to legacy. Set it to langgraph for new AI tasks only. Existing tasks retain their original engine. Both modes use the same business database and guarded generation steps.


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

4. Copy the Sprint 2 block from .env.example into your existing .env if absent. Set AI_ENABLED=true after configuration. WIKI_SEARCH=true sends the topic to Wikipedia. Set false to use only provided materials. Gemini receives the topic, instructions, submitted text, URLs, selected excerpts and revision context. Free services may use submitted content for product improvement. Use only public or authorized non-sensitive material.
5. Start one instance and keep the PC online. Ctrl+C allows the active job to finish.

```powershell
.\.venv\Scripts\python.exe bot.py
```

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

AI_DAILY_CALLS counts generation attempts across the database per UTC day. AI_TASK_CALLS includes retries and revisions over the task lifetime. The defaults are 10 and 6. AI_RETRIES defaults to one retry for recoverable errors outside automatic improvement. AI_INPUT_TOKENS defaults to a conservative 32,000 UTF-8 byte estimate including schema and overhead. AI_OUTPUT_TOKENS defaults to 6,000 provider tokens. Large inputs or revisions can exceed limits. Usage and error categories are recorded without raw provider errors or prompts. Keep JSON logs and SQLite files private.

## Offline validation

Both commands use disposable databases and mocked external services. Test discovery is offline. Running -m tools.check_gemini directly without --check-only requests live generation after verification, outside the Discord task budget. The second command runs one example from slash command through approval.

```powershell
.\.venv\Scripts\python.exe -B -m unittest discover -v
.\.venv\Scripts\python.exe -B -m tests.test_pipeline
```
