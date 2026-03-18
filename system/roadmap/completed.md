---
description: Completed development phases and features.
---

# Completed Phases

## Phase 0 — Repo + DevEx Foundation ✅
- `uv` setup with `pyproject.toml`
- `ruff` + `mypy` + `pytest` + `pre-commit`
- Docker: `Dockerfile`, `docker-compose.yml` (pgvector + redis)
- Config via `pydantic-settings` + `.env.example`
- Structured JSON logging, request_id correlation, secret redaction

## Phase 1 — Core DB + API Primitives ✅
- Threads, messages, runs, run_events, memory_items (placeholder)
- SSE via Redis Streams (resume from Last-Event-ID)
- Redis: rate limit, cache, short-term message list
- Local-first LLM provider with OpenAI fallback + stub
- API-key middleware (admin + per-user keys)
- Alembic + pgvector extension
- User system with main thread per user
- Simplified API: `POST /v1/messages`

## Phase 2 — Run Lifecycle Hardening ✅
- Idempotency: `Idempotency-Key` header → same run_id
- One active run per thread (Redis lock: `lock:thread:{id}:run`)
- Cancel-previous policy (new message cancels in-progress run)
- Run cancellation: `POST /v1/runs/{id}/cancel`
- Retry policy: retry count, backoff, retry endpoint

## Phase 2.5 — Admin Dashboard ✅
- Authentication + onboarding flow (first admin user)
- Dashboard overview stats
- Users page: hierarchical nav (Users → Threads → Chat), promote/demote admin
- Runs page: table layout, status tabs, time filters, deep linking
- Chat view: auto-expand failed runs, event timeline, retry/cancel
- Playground: SSE streaming, markdown rendering, partial message display
- Code splitting (bundle reduced 531KB → 307KB)
- Error boundaries, React Query optimization

## Phase 2.6 — Python 3.14 + UUIDv7 Migration ✅
- Upgraded Python 3.12 → 3.14 for stdlib `uuid7()`
- Replaced `uuid4()` with `uuid7()` across all models
- `ORDER BY id` gives chronological order (UUIDv7 = time-ordered)
- Removed `uuid7` third-party package

## Phase 2.7 — SQLAlchemy Async Fixes ✅
- `contains_eager()` for Thread joins (avoids duplicate JOINs)
- Refresh user after `update_last_seen()` to prevent expired attribute access
- Proper eager loading patterns

## Phase 3 — Celery Migration ✅
- Celery setup (Redis broker)
- `generate_run(run_id)` Celery task
- Toggle: `USE_CELERY=true` env var
- Worker reliability: retries, backoff, task time limits
- Docker Compose profiles: `api`, `worker`, `beat`
- Flower monitoring (port 5555)

## Phase 4 — Event Durability + Replay ✅ (in #33)
- `deleted_at` soft-delete field on `runs` table (migration: `add_deleted_at_to_runs`)
- Backfill migration: `backfill_cancelled_runs_message_id`
- `persist_run_events()` in `chat_runner.py` — persists terminal events to `run_events` DB table
- DB fallback in SSE: `get_events_from_db()` + `stream_exists()` in `redis_events.py`
- `GET /v1/runs/{id}/events/list` endpoint — JSON event list for dashboard timeline (not SSE)
- `prune_old_runs` Celery Beat task — daily at 03:00 UTC, soft-deletes runs past retention
- Beat schedule entry in `celery_app.py` for automatic prune job
- Retention config: `EVENT_RETENTION_DAYS` env var (default: 365)
- Redis stream key changed to `run:{run_id}:events` (was `stream:run:{run_id}`)

## Phase 2.5 — Run-Centric Dashboard (v2, in #33) ✅
- `EventTimeline` component: hierarchical viz, icons, expand/collapse, filter chips, copy JSON
- `RunCard` component: canonical run status display with icon/color config
- `ChatMessage` component: messages with run badges (status, duration, "events" link)
- Run status badges on thread messages: links to runs page event timeline
- Auto-refresh events for active runs (2s polling via React Query)
- Settings page: basic system info, LLM config, API links (read-only for now)
- Threads page removed — chat now fully integrated into Users page
- `run-utils.ts`: shared status config, duration/time formatting utilities
- `constants.ts`: centralized React Query stale times and pagination constants

## Phase 5 — Context Manager ✅
- Short-term memory capped at 15 messages (`short_term_memory_size`)
- Context assembly: Redis short-term memory with Postgres fallback
- Token budgeting removed (15 messages never overflows 128k models; Phase 6 prompt packer replaces this)
- Summarization removed (lossy, expensive at scale; Phase 6 semantic retrieval replaces this)

## Phase 6 — Hierarchical Memory with pgvector (In Progress)

### 6.1 Embedding Pipeline ✅
- `OpenAICompatibleEmbeddingProvider` — calls `/v1/embeddings` (works with MLX server, vLLM, any OpenAI-spec server)
- Separate `EMBEDDING_BASE_URL` config — decoupled from LLM server (different port)
- Cache embeddings by content hash in Redis (`EMBEDDING_CACHE_TTL=86400`)
- Batch embedding support (`EMBEDDING_BATCH_SIZE=32`)
- Safe re-embed job: `reembed_all` Celery task — batch-resumable, model-change-safe
- Admin endpoints: `POST /v1/admin/reembed`, `GET /v1/admin/reembed/status`
- Migration: `memory_items` — Vector(768), `user_id`, `embedding_model`, `content_hash`, `source_message_id`, HNSW index

### 6.2 Qwen3 Thinking Trace — Strip, Surface, Persist ✅
- `_stream_with_thinking_filter()` async generator — parses raw MLX token stream, routes tokens to `content`, `thinking`, `thinking_done`
- Three SSE event types: `run.thinking_step` (ephemeral sentence-level summaries), `run.thinking` (durable full trace on `</think`)
- Stackable traces: `thinking_traces: list[str]` array supports N thinking blocks per run
- DB persistence: summary only (first sentence ≤120 chars); full chain-of-thought discarded
- Frontend: `ThinkingBubble` component, playground live stacked traces, chat message view chips

### 6.2.1 Critical Path Performance ✅
- Collapsed API handler DB round trips
- Merged run + thread DB queries into single JOIN
- Pipelined pre-token Redis events via `emit_events_batch()`
- Reduced cache-hit streaming delay (100ms vs 1s for 100-word cached response)
- Batched DB event inserts

### 6.3 Semantic Retrieval ✅
- `retrieval.py` — `recall_memories()` with pgvector cosine search, HNSW-indexed, graceful degradation
- `packer.py` — `pack_context()` assembles system prompt (tools + core memory + recalled memories) + conversation history
- Config: `memory_recall_enabled`, `memory_recall_k`, `memory_recall_threshold`
- Kill switch for retrieval, stub provider skip
- `_strip_thinking_tags()` helper for robust `halt` handling (including unclosed tags)

### Core Memory CRUD ✅
- `user_core_memory` table: user_id, key, value, updated_at
- Core memory CRUD endpoints: `GET/PUT /v1/users/{id}/core-memory`
- Agent self-update via `core_memory_save` / `core_memory_remove` tool calls
- Minimal tool-calling loop added (Phase 7.0 preview)

## Phase 7.0 — Agentic ReAct Loop ✅
- `chat_with_tools(messages, tools)` on `LLMProvider` ABC (all 3 providers)
- `complete_with_fallback()` — non-streaming tool-aware completion with provider fallback
- ReAct loop in generator: tool calls → execute → inject result → re-call → repeat until text
- SSE events: `tool.started`, `tool.finished` (with `duration_ms`), `run.responding`, `run.thinking_started`
- `pack_context()` centralises system prompt assembly (tools + core memory + recalled + history)
- `LOCAL_LLM_MODEL_FAMILY` config — scopes `chat_template_kwargs` to Qwen3 only
- `stream_chat_final()` — real streaming for post-tool final response with `<think>` filtering
- `stream_final_with_fallback()` in selector — streaming with automatic provider fallback
- OpenAI `reasoning_content` extraction — GPT-5 mini thinking surfaced alongside Qwen3 `<think>` tags
- `OpenAIProviderError` typed exception — proper error handling in fallback chain
- Individual tool call cards (agent-trace.tsx: `ToolStepCard` + `AgentSteps`)
- ThinkingBubble simplified to spinner-only (tool details in AgentSteps)
- `asyncio.gather()` for parallel memory fetches in packer (50-150ms saved)
- Single-query core memory upsert check (2 SELECTs → 1 aggregate)
- Fire-and-forget `sync_message_to_memory()` in generator

## Current Version: 0.6.1 (branch: feat/core-memory)
Latest work: Phase 7.0 complete + graceful degradation foundations, 86 tests passing
