# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What This Is

A RAG-powered Slack bot ("Heron") that serves as a virtual teaching assistant for a university course. Students @mention the bot in Slack, it retrieves relevant chunks from the course materials stored in Pinecone, and generates answers with page citations via LiteLLM. All course-specific content lives in `course_config.yaml`; the code is course-agnostic, so the same bot adapts to any course.

## Commands

Python 3.12 (pinned via `.python-version`).

```bash
# Run the bot locally (requires .env with all credentials)
source .venv/bin/activate
python -m bot.app

# Sync Google Drive materials to Pinecone
python scripts/sync_drive.py
python scripts/sync_drive.py --dry-run    # preview only
python scripts/sync_drive.py --clear      # wipe and re-sync

# Other utility scripts
python scripts/setup.py                   # interactive wizard to generate course_config.yaml (for adapting to a new course)
python scripts/setup.py --validate        # validate the current course_config.yaml
python scripts/ingest.py                  # alternative ingestion entry point (operates on a local directory rather than Drive)
python scripts/schedule_thanks_message.py      # one-shot: queue an end-of-semester message via Slack chat.scheduleMessage (template; edit MESSAGE/POST_AT before reuse)
python scripts/schedule_back_online_message.py # one-shot: same chat.scheduleMessage pattern, used for a post-exam "back online" announcement (template; edit MESSAGE/POST_AT/CHANNEL_NAME before reuse)

# Install dependencies
pip install -r requirements.txt

# No test suite exists
```

Deployed on Railway via `Procfile` (worker process, Socket Mode — no HTTP server). Procfile invokes `python bot/app.py` directly; locally, `python -m bot.app` is equivalent.

## Architecture

### RAG Pipeline Flow

```
User @mentions bot in Slack
  → bot/app.py: handle_question()
    → bot/rag/retriever.py: retrieve_chunks()
      → bot/rag/embeddings.py: get_embedding() [OpenAI text-embedding-3-large, 3072 dims]
      → bot/rag/vectorstore.py: VectorStore.query() [Pinecone, cosine similarity]
    → bot/rag/generator.py: generate_answer()
      → LiteLLM completion (multi-provider: OpenAI/Anthropic/Google)
      → Appends source citations + model attribution
    → bot/analytics.py: log_query()
```

### Two-Layer Config System

1. **`course_config.yaml`** — Course-specific content: bot identity, system prompts, topic categories, UI labels, default settings. Loaded once as singleton dataclasses via `bot/course_config.py:get_config()`.
2. **`bot/config.py`** — Reads env vars, falls back to course_config defaults. All other modules import from here.

Prompts use `{course_name}` and `{subject_area}` placeholders, filled at runtime by `CourseConfig.formatted_prompts`.

The slash command name (`/heron`) is set in `course_config.yaml:bot.slash_command` and must match the command registered in the Slack app config. Adapting the bot to a different course requires updating both.

### Ingestion Pipeline

```
Google Drive folder
  → bot/ingestion/gdrive.py: list/download files
  → bot/ingestion/sync.py: DriveSync orchestrates (tracks state in data/sync_state.json)
    → parsers: pdf_parser.py, doc_parser.py, md_parser.py (extracts pages with page numbers)
    → bot/ingestion/chunker.py: splits into overlapping chunks preserving page refs
    → bot/ingestion/metadata.py: ChunkMetadata dataclass (doc_id, pages, class_date, etc.)
    → bot/rag/embeddings.py: batch embed → bot/rag/vectorstore.py: upsert to Pinecone
```

Markdown files support YAML frontmatter (`date`, `topic`) that becomes `class_date`/`class_topic` metadata on chunks.

#### Transcript Timestamps

Markdown files with "transcript" in the filename (case-insensitive) are parsed as transcripts. `[HH:MM:SS]` patterns at line beginnings are used as section boundaries (analogous to `<!-- Page N -->` markers). Each chunk gets `timestamp_start`/`timestamp_end` metadata, and citations display as "Title, around the 7:00 mark" instead of page numbers. After adding or modifying transcript files, run `/heron resync` to re-ingest with timestamp metadata.

#### Citation Formatting and Source Ordering

Sources in the **Sources:** section of answers are ordered by type: readings first, slides second, transcripts last. Type is detected by filename keywords (`reading`, `slide`, `transcript`, case-insensitive).

Citation formats vary by source type:
- **Readings**: `Course Reader 2025 pp. 42-55` (title from Drive filename + page numbers)
- **Slides**: `Class 19 Slides, slide 5` (class number extracted from leading digits in filename, e.g., `19.2026 - Slides - ...`)
- **Transcripts**: `Class 5 Transcript, around the 7:00 mark` (timestamps from `[HH:MM:SS]` markers in the file)

#### Citation Titles

Chunk titles (shown in the **Sources:** section of answers) are derived from the Google Drive filename. The title generation pipeline:
1. `sync.py` computes `default_title` from the Drive filename (strips extension, replaces `_`/`-` with spaces, title-cases, collapses whitespace)
2. For **PDF/DOCX** files: parsers return 2-tuples `(page_num, text)`, so `default_title` is always used
3. For **Markdown** files: `md_parser.py` returns 3-tuples `(page_num, text, source_title)` where `source_title` comes from `### Source` sections in the markdown, or falls back to the Drive filename passed via `default_source` parameter
4. The chunker propagates `source_title` if present; `sync.py` falls back to `default_title` otherwise

**Important:** Markdown files are written to temp files for parsing. The `default_source` parameter must be passed to `extract_text_from_markdown()` so it uses the real Drive filename, not the temp path.

### State Files (all in `data/`)

- `sync_state.json` — Tracks synced file IDs + modification times (incremental sync)
- `analytics.json` — Live query log (last 1000) + reaction feedback. Overflow past 1000 is archived, not discarded (see below)
- `analytics_archive.jsonl` — Append-only full query history (gitignored; may contain user IDs + raw questions). Rows evicted from `analytics.json` are appended here before truncation. Read via `analytics.load_full_history()`; deleted only via `/heron archive-purge`
- `privacy_state.json` — Users who've seen the privacy notice
- `admin_state.json` — Current model selection (persists across restarts)

### Slack Event Handling (bot/app.py)

- `@mention` in allowed channels → RAG pipeline
- DMs → admin-only, with first-time privacy notice
- Slash command `/heron` → `status`, `health`, `sync`, `resync`, `model [name]`, `ingest`, `export`, `clear-privacy`, `reset-analytics`, `archive-purge`. Note: `export` dumps the full archived history; `reset-analytics` clears only the live working set (spares the archive); `archive-purge` is the only command that deletes the archive
- Reactions (thumbs up/down) → feedback logging
- Background thread: auto-sync every `SYNC_INTERVAL_HOURS` (default 24) + weekly analytics report

### Slack Bot Scopes

The bot's installed scopes are: `app_mentions:read, chat:write, im:read, im:history, im:write, channels:history, commands, files:read, reactions:read`. Notably **missing**: `channels:read` and `groups:read` — so `conversations.list` will fail with `missing_scope`. To address a channel from a one-shot script, pass the channel name (with `#`) directly to `chat.postMessage` / `chat.scheduleMessage`; Slack resolves it server-side and returns the channel ID in the response. The bot must already be a member of the target channel.

### Socket Mode Connection (bot/app.py)

Uses `SocketModeHandler.connect()` (non-blocking) instead of `start()` (which blocks forever on `Event().wait()`). A two-layer health-check loop runs every 30 seconds: first checks whether the WebSocket is alive via `handler.client.is_connected()` (inspects the actual SSL socket, no I/O), then verifies Slack REST API reachability via `auth.test` (catches token revocation or network failures). If 3 consecutive checks fail at either layer, the handler is torn down and a fresh connection is established with exponential backoff (5s → 300s max). This prevents the bot from going deaf after `BrokenPipeError` or other WebSocket failures — a known issue where the process stays alive but stops receiving events.

### LLM Model Handling

Default model is `anthropic/claude-sonnet-4-6`. Models are organized by quality tier in `AVAILABLE_MODELS` dict in `bot/app.py` (8 models across 3 tiers: Opus 4.8/Sonnet 4.6/Haiku 4.5 for Anthropic; gpt-5.5 flagship with gpt-5.4-mini/nano; gemini-2.5-pro and gemini-3.5-flash). The generator (`bot/rag/generator.py`) detects model type and adjusts parameters:
- Anthropic Opus/Sonnet 4.6 and earlier: enables extended thinking with `budget_tokens=5000` (legacy mode), `max_tokens=13000` covers both thinking and 8000 output tokens, requires `temperature=1`
- Anthropic Opus/Sonnet 4.7+: enables adaptive thinking without budget constraints, uses default temperature (more flexible)
- Anthropic Haiku: standard completion, `temperature=0.3` (does NOT support extended thinking)
- OpenAI reasoning models (o1/o3/o4/gpt-5 series, incl. gpt-5.5): skips temperature
- Gemini: `temperature=0.3`

### Exam Cutoff

Configured in `course_config.yaml` under `exam_cutoff`. When enabled and the cutoff datetime passes, the bot replies with a configurable message instead of processing questions. Check runs after help/ping handlers but before rate limiting, so even admins see the cutoff. Uses timezone-aware comparison via `zoneinfo`.

### Rate Limiting

`RATE_LIMIT_PER_DAY` caps per-user questions in 24 hours; admins are exempt. The default in `course_config.yaml` is `0`, which means **unlimited** — the check in `bot/app.py:handle_question()` short-circuits when the value is `<= 0`. To re-enable a cap, set `rate_limit_per_day` in `course_config.yaml` to a positive integer, or set `RATE_LIMIT_PER_DAY` as an env var on Railway (env var wins over YAML).

### Sync State Resilience

`sync_state.json` tracks which Drive files are indexed in Pinecone. If you mount a persistent volume for `data/` (e.g., a Railway volume at `/app/data`), this file survives redeploys; otherwise the sync auto-rebuilds state from Pinecone when the state file is empty: it batch-fetches `{doc_id}_chunk_0` for each Drive file to detect what's already indexed. State is saved incrementally after each file ingestion (not just at the end), so a crash mid-sync doesn't lose all progress.

To keep the rebuild from masking edits, each chunk stores `source_modified_time` (the Drive `modifiedTime` at index time) in its Pinecone metadata; the rebuild reads chunk_0's value back via `DriveSync._resolve_indexed_time` instead of assuming the current Drive time, so a file edited before a state loss is correctly detected as changed. Chunks indexed before this field existed fall back to current Drive time (re-ingest them with `/heron resync` to backfill).

## Environment Variables

Required: `SLACK_BOT_TOKEN`, `SLACK_APP_TOKEN`, `PINECONE_API_KEY`, `OPENAI_API_KEY`

Plus at least one LLM provider key: `ANTHROPIC_API_KEY`, `GEMINI_API_KEY`, or OpenAI (shared key).

Google Drive sync needs: `GDRIVE_FOLDER_ID` + either `GOOGLE_SERVICE_ACCOUNT_JSON` (JSON string for Railway) or `GOOGLE_SERVICE_ACCOUNT_FILE` (path for local dev).

See `.env.example` for the full list with descriptions.

## Key Design Decisions

- **Embeddings always use OpenAI** (`text-embedding-3-large`) regardless of which LLM generates answers — the embedding model and Pinecone index are coupled.
- **LiteLLM** abstracts all LLM providers with a single `completion()` call. Model names use provider prefixes: `gemini/gemini-3.5-flash`, `anthropic/claude-sonnet-4-6`, or bare names for OpenAI.
- **Two answer modes**: if chunks meet `SIMILARITY_THRESHOLD` → grounded answer with citations; otherwise → general knowledge answer with disclaimer.
- **Thread context**: in threaded replies, fetches up to 3 previous Q&A exchanges for conversational continuity.
- **Singleton patterns**: OpenAI client, Pinecone client/index, and course config are all lazy-initialized singletons.
- **Socket Mode auto-reconnect**: Uses `connect()` + health-check loop instead of `start()`, because `start()` blocks forever and masks dead WebSocket connections. See "Socket Mode Connection" section above.

## Planning Documents

If you keep design documents and implementation plans, the convention is `docs/plans/YYYY-MM-DD-<topic>.md`. Write a plan before substantive multi-file changes and keep it after the work ships as a record of decisions.
