# Nick's Agent — Production Roadmap

> Personal super-agent platform: tool execution, sandboxed environments,
> hierarchical memory, agent skills, and a webapp frontend.
> Designed for **10M+ simultaneous users** and **1000+ concurrent sandbox executions**.

---

## Priority Matrix — Path to 10M Users

> **What actually gates shipping a useful super-agent at scale.**
> Updated 2026-03-17 after scalability assessment.

### 🔴 Critical Path (blocks the product being useful)

| Priority | Phase | What | Why |
|----------|-------|------|-----|
| 1 | 7.0.1 | **Graceful degradation layer** | Circuit breakers, backpressure, and load-shedding — the system must degrade gracefully under load instead of cascading failures. **Ship before adding more features.** |
| 2 | 7.1–7.2 | Tool registry + execution | Without this, the agent is just a chatbot with memory. The tool registry makes it an *agent*; `tool_runs` makes it auditable. |
| 3 | 7.3 | Agent skills | On-demand instruction loading (OpenClaw SKILL.md pattern). Without it, every capability must live in the system prompt — thousands of wasted tokens at 50+ skills. |
| 4 | 13.1 | Webapp frontend | No user-facing interface = no product. Admin dashboard exists but users need their own UI. |

### 🟡 Critical Path (blocks 100K → 1M-user scale)

| Priority | Phase | What | Why |
|----------|-------|------|-----|
| 5 | 12.3 | **PgBouncer + partitioning** | Hard wall at ~50K concurrent users. pool_size=5 is designed for dev. PgBouncer gives 1000+ effective connections without touching Postgres `max_connections`. Table partitioning on `messages`/`run_events` is mandatory (unbounded growth). **Start early — cheap now, painful to retrofit.** |
| 6 | 10 | **Observability** | Can't operate 100K+ users blind. OTel + Prometheus = how you find the bottleneck when p99 jumps from 200ms to 2s. Ship *before* scaling, not after. |
| 7 | 8 | Sandbox executor | The difference between chatbot and useful agent. Web search, code execution, file generation all need sandboxing. K8s Jobs for isolation at scale. |

### 🟢 Important But Not Blocking

| Priority | Phase | What | Why |
|----------|-------|------|-----|
| 8 | 5.5 | Voice input | High user-value, zero architectural dependency. Independent track, ship anytime. |
| 9 | 9 | Heartbeat / autonomy | Differentiator (proactive agent), but agent is already useful without it. |
| 10 | 11 | Security hardening | Needed before public launch but not for alpha. |

### 📊 Scale Thresholds (assessed 2026-03-17)

| Scale | Bottleneck | Required Changes |
|-------|-----------|-----------------|
| **1K users** | None | Current config works |
| **5K users** | Postgres pool pressure | Increase `db_pool_size=20` |
| **50K users** | **Postgres pool exhausted** (15 connections) | Phase 12.3: PgBouncer, `pool_size=50` |
| **100K users** | Redis memory (~7 GB), SSE connections | Redis Cluster (3 nodes), connection tuning |
| **500K users** | All systems under pressure | Phase 12: full K8s, read replicas, PgBouncer |
| **1M users** | Postgres writes, Celery throughput | Sharding, 256+ workers, table partitioning |
| **10M users** | Everything | Distributed architecture, edge CDN, 200+ Redis nodes |

---

## Phase 0 — Repo + DevEx foundation ✅

* [x] `uv` setup: `pyproject.toml`, `uv sync`, `uv lock`
* [x] `ruff` + `mypy` + `pytest` + `pre-commit`
* [x] Docker: `Dockerfile`, `.dockerignore`, `docker-compose.yml` (pgvector + redis)
* [x] Config via `pydantic-settings` + `.env.example`
* [x] Structured logging (JSON), request_id correlation, secret redaction

---

## Phase 1 — Core DB + API primitives ✅

* [x] Threads, messages, runs, run_events, memory_items placeholder
* [x] SSE via Redis Streams (resume from Last-Event-ID)
* [x] Redis: rate limit, cache, short-term message list
* [x] Local-first LLM provider with OpenAI fallback + stub
* [x] API-key middleware (admin + per-user keys)
* [x] Alembic + pgvector extension
* [x] User system with main thread per user
* [x] Simplified API: `POST /v1/messages` (uses main thread by default)

---

## Phase 2 — Run lifecycle hardening ✅

* [x] Idempotency: `Idempotency-Key` on `POST /messages` → return same run_id
* [x] One active run per thread (Redis lock + cancel-previous policy)
* [x] Run cancellation: cancel flag in Redis, checked in generation loop
* [x] Retry policy: exponential backoff, retry endpoint

---

## Phase 2.5 — Admin Dashboard ✅

**React + TypeScript + Vite admin interface.**

* [x] Auth + onboarding flow, admin user system
* [x] Run-centric dashboard (scalable for 10M+ users)
* [x] Users → Threads → Chat hierarchical navigation
* [x] SSE playground with streaming + markdown rendering
* [x] Code splitting, error boundaries, React Query

See `web/TODO.md` for frontend-specific items.

---

## Phase 2.6 — Python 3.14 + UUIDv7 ✅

* [x] stdlib `uuid7()` across all models (RFC 9562)
* [x] `ORDER BY id` gives chronological order (no timestamp dependency)
* [x] Better B-tree performance from sequential inserts

---

## Phase 2.7 — SQLAlchemy Async Fixes ✅

* [x] `contains_eager()`, `db.refresh()`, proper eager loading patterns

---

## Phase 3 — Celery migration ✅

* [x] Redis broker, `generate_run` task, SSE streams from Redis
* [x] Retries with exponential backoff, hard + soft time limits
* [x] Dead-letter strategy: failed tasks → `dead_letter:runs` Redis list
* [x] Admin endpoints: `GET/DELETE /v1/admin/dead-letters`

**Notes:** `USE_CELERY=true` for production, asyncio for dev.

---

## Phase 4 — Event durability + replay ✅

* [x] Critical events persisted to Postgres `run_events`
* [x] SSE auto-replay: Redis first, DB fallback (`get_events_from_db`)
* [x] Retention: Redis MAXLEN/TTL + DB prune job (soft-delete → hard-delete cascade)
* [x] Enriched event data: `user_id`, `trigger_message_id`, `model`, `duration_ms`, `input_message_count`
* [x] New events: `run.started`, `llm.request`, `llm.cache_hit`
* [x] All meaningful events persisted to DB (not just terminal states)
* [x] Consistent data between Redis and DB for `run.cancelled`
* [x] Removed redundant `error` event (only `run.failed` with `error_type`)

---

## Phase 5 — Context manager ✅

* [x] Short-term memory capped at 15 messages (`short_term_memory_size`)
* [x] Context assembly: Redis short-term memory with Postgres fallback
* ~~Token budgeting~~ — removed (15 messages never overflows 128k models; Phase 6 prompt packer replaces this)
* ~~Summarization~~ — removed (lossy, expensive at scale; Phase 6 semantic retrieval replaces this)

---

## Phase 5.5 — Voice input (Speech-to-Text)

**Independent of memory and tool logic — output is plain text that flows into the existing
`POST /v1/messages` pipeline unchanged. Safe to implement any time.**

**Transcription provider (mirrors LLM provider priority):**

| Priority | Provider | Model | Notes |
|----------|----------|-------|-------|
| 1 | Local (`faster-whisper`) | `large-v3` | Runs on CPU (128GB RAM), or GPU if VRAM allows |
| 2 | OpenAI API | `whisper-1` | Fallback — cost per minute |

* [ ] `POST /v1/messages/voice` — accepts multipart audio (`webm`, `mp4`, `wav`, `m4a`)
* [ ] Transcription service abstraction (`services/stt/`) mirroring LLM provider pattern (local → API fallback)
* [ ] Local provider: `faster-whisper` with configurable model size (`STT_MODEL`, default `large-v3`)
* [ ] OpenAI provider: `/v1/audio/transcriptions` fallback (`STT_FALLBACK_PROVIDER`)
* [ ] Transcribed text injected into existing message pipeline — no downstream changes required
* [ ] Store `audio_url` + `transcription` in `message.metadata_` for audit/replay
* [ ] Language detection + optional language hint param (`?lang=pt` etc.)
* [ ] Frontend: microphone button in Playground (hold-to-record or toggle)
* [ ] Frontend: live audio waveform visualization during recording and playback (UX — shows the user their voice is being captured)

---

## Phase 6 — Hierarchical memory with pgvector

**Replace naive context loading with semantic retrieval.
This is the real long-term memory layer — no lossy summarization.**

### 6.1 Embedding pipeline (async, non-blocking) ✅

### 6.2 Qwen3 thinking trace — strip, surface, persist ✅

**Goal:** Prevent `<think>...</think>` blocks from leaking into the chat, stream them
as a separate live UI element, and persist a lightweight audit record.

**What was built (on branch `feat/memory-embedding-pipeline`):**

* [x] `_stream_with_thinking_filter()` async generator in `generator.py` — parses the raw
      MLX token stream and routes tokens to three kinds: `content`, `thinking`, `thinking_done`
* [x] Three SSE event types emitted during a run:
  * `run.thinking_step` — ephemeral sentence-level summaries (throttled: 2s interval, 5-step cap per block; ~95% fewer Redis writes vs per-token)
  * `run.thinking` — durable, full trace emitted once on `</think>` with `{content, index, word_count}`
* [x] **Stackable traces** — `thinking_traces: list[str]` array supports N thinking blocks per run
      (one per agentic loop iteration in Phase 7); each block gets a 0-based `index`
* [x] **DB persistence — summary only (Path B):**
      `_extract_thinking_summary()` extracts the first sentence (≤120 chars) before DB staging.
      Full chain-of-thought is intentionally discarded — it can be 500–2000+ words (Qwen3 tends
      to be very verbose), is barely human-readable, and is only useful during live streaming.
      Stored `run_events` record: `{summary, index, word_count}` — no `content`.
* [x] `web/src/lib/thinking-utils.ts` — `ThinkingTrace` type, `extractThinkingSummary()`,
      `formatThinkingDuration()`
* [x] `web/src/components/thinking-bubble.tsx` — shared collapsible chip (summary label +
      optional expandable full trace; spinner while active)
* [x] **Playground** (`playground.tsx`) — live stacked `ThinkingTrace[]` state; traces persist
      above the response after completion (cleared only on next send); full trace expandable
      during streaming (SSE `run.thinking` sends full `content`)
* [x] **Chat message view** (`chat-message.tsx`) — eagerly fetches run details, renders
      `ThinkingBubble` chips above the message bubble using the stored `summary`; no expand
      (full trace not in DB); `~N words` label from persisted `word_count`
* [x] `_strip_thinking_tags()` helper in `generator.py` — robust stripping that handles both
      closed `<think>...</think>` and unclosed `<think>...EOF` blocks (models sometimes don't
      close the thinking block, especially when interrupted or on long reasoning chains)

**Design decisions to keep in mind for Phase 7:**

* The SSE `run.thinking` event still carries the full `content` field — the playground gets
  the full trace live. Only the DB staging drops it. If you ever want replay of full traces,
  change `_extract_thinking_summary()` to store `content` instead.
* When Phase 7 introduces the multi-iteration loop, each iteration produces one
  `run.thinking` event. The `index` field sequences them correctly. The frontend already
  handles N traces — no UI changes needed for the multi-iteration case.
* `run.thinking_step` events are **not** persisted to DB (intentional — they're ephemeral
  sentence-level summaries; only the closed `run.thinking` event is persisted). The DB fallback SSE
  replay will show the thinking summary chip but won't re-stream individual steps.
* OpenAI fallback degrades gracefully — no `<think>` blocks, no thinking chips shown.

* [x] Celery task: `embed_messages` — embeds messages after run completion, stores in `memory_items`
* [x] `OpenAICompatibleEmbeddingProvider` — calls `/v1/embeddings` (works with MLX server, vLLM, any OpenAI-spec server)
* [x] Separate `EMBEDDING_BASE_URL` config — decoupled from LLM server (different port)
* [x] Cache embeddings by content hash in Redis (`EMBEDDING_CACHE_TTL=86400`)
* [x] Batch embedding support (`EMBEDDING_BATCH_SIZE=32`)
* [x] Safe re-embed job: `reembed_all` Celery task — batch-resumable, model-change-safe
* [x] Admin endpoints: `POST /v1/admin/reembed`, `GET /v1/admin/reembed/status`
* [x] Migration: `memory_items` — Vector(768), `user_id`, `embedding_model`, `content_hash`, `source_message_id`, HNSW index

### 6.2.1 Critical path performance ✅

**Optimized the path from `POST /v1/messages` to first visible token:**

* [x] Collapsed API handler DB round trips: removed second `flush()` for run (set `run.id` via `uuid7()` explicitly)
* [x] Merged run + thread DB queries into single JOIN in generator (1 fewer round trip)
* [x] Pipelined pre-token Redis events via `emit_events_batch()` — `run.created + run.started` and `llm.request + message.created` sent in single pipeline (2 fewer Redis round trips before first token)
* [x] Reduced cache-hit streaming delay: `asyncio.sleep(0.01)` → `0.001` (100-word cached response: 100ms vs 1s)
* [x] Reduced cancellation check frequency: every 10 words instead of every word
* [x] Batched DB event inserts: `db.add_all()` instead of 6-8 individual `_stage_event_to_db()` calls
* [x] Column-level SELECT in `get_or_load_messages` DB fallback (skip `metadata_` and other unused fields)
* [x] Suppressed per-token debug logs in `emit_event` (too noisy at scale)

### 6.3 Memory tiers (Letta/OpenClaw-inspired) ✅

| Tier | Description | Storage | Injection |
|------|-------------|---------|-----------|
| **Core memory** | Always-in-context facts (name, prefs, active projects) | `core_memory_entries` table (structured key-value) | Prepended as system message every run |
| **Recall memory** | Searchable message history | `memory_items` (pgvector HNSW) | Top-k semantic recall per user message |
| **Archival memory** | Long-term explicit facts ("remember this") | `memory_items` with `type='archival'` | Retrieved on demand via memory tools |

* [x] `core_memory_entries` table: user_id (FK), key, value, updated_at (migration: `add_user_core_memory`)
* [x] Core memory CRUD endpoints: `GET/PUT/DELETE /v1/users/{id}/core-memory`, `GET/PUT /v1/users/me/core-memory`
* [x] Core memory cached in Redis (`CORE_MEMORY_CACHE_TTL=3600`), invalidated on write
* [x] Agent self-updates core memory via `core_memory_save` and `core_memory_remove` tool calls
* [x] HNSW index on `memory_items.embedding` (pgvector `vector_cosine_ops`)
* [x] Prompt packer (`services/memory/packer.py`): `pack_context()` assembles system prompt (tool instructions + core memory + recalled memories) + conversation history
* [x] Config: `CORE_MEMORY_CACHE_TTL`, `CORE_MEMORY_MAX_ENTRIES=50`, `CORE_MEMORY_MAX_VALUE_LENGTH=5000`

### 6.3.1 Semantic retrieval ✅

* [x] Top-k semantic recall per user message (`services/memory/retrieval.py`)
* [x] Configurable k (`MEMORY_RECALL_K=5`) and cosine distance threshold (`MEMORY_RECALL_THRESHOLD=0.5`)
* [x] Kill switch: `MEMORY_RECALL_ENABLED=true` — one env var to disable retrieval globally
* [x] Graceful degradation: stub provider → skip retrieval; embedding failure → empty result; DB error → rollback + empty result (never blocks generation)
* [x] `recall_memories()` uses `CAST(:param AS vector)` for pgvector compatibility with SQLAlchemy bind params
* [x] `format_recalled_memories()` renders memories as tagged bullet list with dates for injection into system prompt
* [ ] Hybrid search: vector similarity + keyword (for exact matches like dates, IDs, proper nouns where cosine distance fails)
* [ ] Relevance scoring and deduplication before injection (currently relies on threshold only)
* [ ] Token-aware packing: retrieved memories compete with message history for budget (not critical at 128k context, but will matter when skills inject long prompts)

> **⚠️ Scale concern:** At 1M users × 50 memories = 50M rows, the HNSW index handles ANN search
> fine, but the `WHERE user_id = :id` filter runs *after* the vector scan. Add a composite index:
> `CREATE INDEX ON memory_items (user_id) WHERE embedding IS NOT NULL` so Postgres filters by
> user *before* entering ANN. Do this in the next migration.

### 6.4 Ingestion endpoints

* [ ] `POST /v1/ingest/text` — text + metadata → chunk → embed → store
* [ ] `POST /v1/ingest/file` — file upload → extract text → chunk → embed (plain text and simple docs only for now)
* [ ] Idempotent ingestion (content hash dedup)
* [ ] Chunking strategies: fixed-size, semantic, document-aware

> **DLC — Multimodal file & image handling** *(deferred to post-Phase 8)*
>
> Full file ingestion (PDF, XLSX, DOCX, images) and image understanding require the sandbox
> executor and tool system to be in place first — only then can we properly decide what runs
> in-process, in a Celery task, or in an isolated sandbox. Designing this before Phase 8
> would mean revisiting every decision.
>
> Planned architecture (to be detailed when sandbox is ready):
> - **Images:** NSFW safety classifier (fast gate) → vision LLM (`qwen2.5-vl:7b` local or GPT-5 mini fallback, separate from text provider) → content-type detection → specialized tools (`pyzbar` for QR, Tesseract/Surya for OCR) → embed description + extracted text into `memory_items`
> - **Documents (PDF/DOCX/XLSX):** Docling parser (state of the art, handles tables + layout) → size check → small: inject into context directly / large: chunk → embed → `memory_items`
> - **File creation by the agent:** agent can produce files (reports, exports, code) inside the sandbox; output artifacts collected from `/output/artifacts/` and persisted to object storage — design deferred to Phase 8 (sandbox is the natural place for this)
> - **Storage:** raw uploaded files go to MinIO/S3 (local MinIO container) — object storage interface needed before this can ship
> - **Sandbox boundary:** heavy parsing (large PDFs, scanned docs with OCR) and safety classification run inside sandbox; lightweight extraction stays in-process

### 6.5 Memory tools (agent-callable) 🟡

* [x] `core_memory_save(key, value)` — save/update core memory (via tool call in agentic loop)
* [x] `core_memory_remove(key)` — remove core memory entry (via tool call in agentic loop)
* [ ] `memory_search(query)` — semantic search across recall + archival (uses `recall_memories()` under the hood)
* [ ] `memory_remember(fact)` — store to archival memory (`memory_items` with `type='archival'`)
* [ ] `memory_forget(memory_id)` — soft-delete a memory item

---

## Phase 7 — Tool system + agent skills

**The agent's hands. Typed, permissioned, auditable tool execution
with an on-demand skill system inspired by OpenClaw.**

### 7.0 Agentic generation loop (ReAct via function calling) ✅

**This is the core architectural change that makes the system an agent.**
The single LLM call in `generator.py` becomes an iterative loop using the
OpenAI function calling protocol — natively supported by Qwen3 via MLX/vLLM and
by the OpenAI fallback provider.

**What was built (on branch `feat/core-memory`):**

* [x] `chat_with_tools(messages, tools) → ToolCallResponse | TextResponse` on `LLMProvider` ABC
* [x] Implemented in `LocalLLMProvider`: OpenAI-compatible `/v1/chat/completions` with `tools` param
* [x] Implemented in `OpenAIProvider`: standard function calling
* [x] Implemented in `StubProvider`: simulate tool calls for testing (returns `core_memory_save` when prompted)
* [x] `complete_with_fallback()` in `selector.py` — non-streaming tool-aware completion with provider fallback chain
* [x] `AGENT_MAX_ITERATIONS` env var (default: `10`) — guard against infinite loops
* [x] ReAct loop in `generator.py`: tool calls → execute → inject result → re-call LLM → repeat until text response or iteration limit
* [x] SSE events for tool execution: `tool.started`, `tool.finished` with name, arguments, result, iteration index
* [x] `_strip_thinking_tags()` handles both closed and unclosed `<think>` blocks robustly
* [x] `pack_context()` centralises prompt assembly (system + core memory + recalled memories + history)
* [x] `LOCAL_LLM_MODEL_FAMILY` config — scopes `chat_template_kwargs` to Qwen3 only (DeepSeek and generic models work without injection)
* [x] `stream_chat_final()` on provider ABC — streams final response with `<think>` tags filtered
* [x] `stream_final_with_fallback()` in selector — real streaming for post-tool final response
* [x] `run.responding` SSE event — signals transition from thinking/tools to composing text
* [x] Per-tool `duration_ms` in `tool.finished` events
* [x] OpenAI `reasoning_content` extraction — GPT-5 mini thinking surfaced as chips
* [x] Individual tool call cards (Claude/Perplexity-style UX) — `agent-trace.tsx` with `ToolStepCard`
* [x] Thinking bubble simplified to spinner-only — tool details moved to `AgentSteps`
* [ ] `LOCAL_LLM_THINKING` per-request toggle — disable for simple chat to reduce latency
* [ ] On iteration limit reached: emit `run.iteration_limit` event, return best available partial response

**Model strategy — reasoning models only:**

| Priority | Provider | Model | Reasoning | Function calling | Notes |
|----------|----------|-------|-----------|-----------------|-------|
| 1 | Local (MLX/vLLM) | `Qwen/Qwen3-4B` | ✅ Thinking mode | ✅ Native | Free, private, ~2GB VRAM (4-bit) |
| 2 | OpenAI | `gpt-5-mini` | ✅ Native | ✅ Native | Fallback — cost per token |
| 3 | Stub | — | ✅ Simulated | ✅ Simulated | Tests only |

**SSE event sequence for a multi-tool run:**

```
run.started
run.thinking        {"summary": "...", "index": N, "word_count": N}
tool.started        {"name": "core_memory_save", "arguments": "{...}", "iteration": 0}
tool.finished       {"name": "core_memory_save", "result": {...}, "iteration": 0}
assistant.token     (final answer streamed, thinking stripped)
assistant.completed
run.completed
```

**Current limitations (to be addressed in 7.1–7.2):**
- Tool definitions are hardcoded in `services/memory/tools.py`, not in a dynamic registry
- No `tool_runs` table — tool executions are logged via SSE events but not durably persisted with structured schema
- No permission tiers or approval workflow
- Tool results are not cached

### 7.0.1 Graceful degradation layer (ship before scaling)

**The system must degrade gracefully under load instead of cascading failures.
This is the prerequisite for running at any meaningful scale.**

**Completed (2026-03-17):**
* [x] `OpenAIProviderError` typed exception — replaces bare `Exception` in OpenAI provider
* [x] All selector functions catch `OpenAIProviderError` alongside `LocalModelUnavailable`
* [x] Fallback failures logged (no more silent `pass` — `llm_fallback_also_failed` in structured logs)
* [x] Health check logs fallback failure reason
* [x] `asyncio.gather()` for parallel memory fetches in `pack_context()` (50-150ms saved)
* [x] Fire-and-forget `sync_message_to_memory()` (5-20ms off critical path)
* [x] Single-query core memory check (merged 2 SELECTs into 1 aggregate)
* [x] Removed artificial sleep from word-by-word emission (`asyncio.sleep(0)` instead of `0.001`)

**Remaining:**
* [ ] **Circuit breaker** for LLM providers — after N consecutive failures in T seconds, skip provider entirely for cooldown period (avoid hammering a dead endpoint)
* [ ] **Backpressure on run creation** — when Celery queue depth exceeds threshold, return `503 Service Unavailable` with `Retry-After` header instead of unbounded queuing
* [ ] **Connection pool health** — expose `db_pool_available` and `redis_connections_available` in health check; pre-emptive 503 when pool is >80% exhausted
* [ ] **SSE heartbeat** — send `:keepalive\n\n` comment every 15s on idle SSE connections (prevents proxy timeouts, detects dead clients)
* [ ] **Graceful shutdown** — on SIGTERM, stop accepting new runs, drain in-progress runs (up to 30s), then exit cleanly
* [ ] **Config for scale milestones** — document recommended config values for 1K, 10K, 50K, 100K users in `.env.example`
* [ ] **Rate limit per-user run concurrency** — max 3 concurrent runs per user (prevents single user from exhausting pool)
* [ ] **Redis memory pressure handling** — monitor `used_memory_rss`, emit warning events when >80% of `maxmemory`

### 7.1 Tool registry

**This is the single most important missing piece. The inflection point from chatbot to agent.**

* [ ] `tools` table: name, description, JSON Schema (params + return), category, permission_tier
* [ ] Tool discovery endpoint: `GET /v1/tools` (agent reads this to know what's available)
* [ ] Permission tiers: `safe` (read-only), `standard` (write), `dangerous` (system, network)
* [ ] Per-user tool allowlists (not every user gets every tool)
* [ ] MCP (Model Context Protocol) adapter: connect external MCP servers as tool sources
* [ ] Migrate existing `memory/tools.py` hardcoded tools into the registry

> **Design note:** The registry interface should be designed for MCP from day one, even if the
> adapter ships later. Each tool should have: `name`, `description`, `input_schema` (JSON Schema),
> `output_schema`, `category`, `permission_tier`, `source` (builtin | mcp | user-defined),
> `timeout_ms`, `max_output_bytes`.

### 7.2 Tool execution + persistence

* [ ] `tool_runs` table: tool_name, input_params, output, duration_ms, error, run_id, iteration
* [ ] Tool events emitted to Redis stream: `tool.started`, `tool.finished`, `tool.result` (partially done — events exist, DB persistence doesn't)
* [ ] Result caching: identical tool calls within TTL return cached result
* [ ] Output size limits: truncate large outputs, store full result in DB/object store

### 7.3 Agent skills (on-demand instruction loading)

**The OpenClaw superpower. Without this, every capability is baked into the system prompt.**

* [x] `skills` table: name, description, prompt (markdown), tools_required, category
* [x] Skills are NOT always in context — agent loads them on demand (like OpenClaw's SKILL.md)
* [x] Skill prompt injected into context only when the agent decides it's relevant
* [x] Skill CRUD endpoints: `GET/POST/PUT/DELETE /v1/admin/skills`
* [x] Skill composition: a skill can require other skills/tools as dependencies (`tools_required` field + runtime validation warning in `read_skill`)
* [ ] Built-in skills beyond memory: `web_search`, `code_review`, `file_management`, `scheduling` *(depends on Phase 8 sandbox executor)*

> **Scale concern resolved:** Two-stage approach implemented — agent sees `<available_skills>` catalog
> (names + one-line descriptions, char-budgeted) in system prompt; calls `read_skill(name)` to load
> full markdown instructions on demand. Redis-cached: catalog 60s TTL, prompts 5min TTL.

### 7.4 Safety policy

* [ ] SSRF/network protection: deny private IP ranges by default, allowlist per tool
* [ ] Timeouts everywhere (tool-level, skill-level, run-level)
* [ ] Max output sizes enforced server-side
* [ ] Secrets redaction in events, logs, and tool outputs
* [ ] Human-in-the-loop: `dangerous` tier tools require explicit user approval

---

## Phase 8 — Sandbox executor

**Isolated execution environment for tool runs that need system access.
Designed for Kubernetes Jobs at scale (1000+ concurrent sandboxes).**

### 8.1 Sandbox executor service

* [ ] `sandbox_executor.run(tool_name, args)` — server-side entry point
* [ ] Input: typed tool name + validated args (never raw commands from model)
* [ ] Resolves to allowlisted command + arguments
* [ ] Returns `SandboxResult { ok, exit_code, stdout, stderr, json_output, artifacts, duration_ms }`

### 8.2 Execution backends (pluggable)

| Backend | Use Case | Isolation |
|---------|----------|-----------|
| **Local subprocess** | Dev mode | Process-level (low) |
| **Docker container** | Staging, single-node prod | Container-level (medium) |
| **Kubernetes Job** | Production at scale | Pod-level + namespace (high) |

* [ ] Backend interface: `SandboxBackend.execute(spec) → SandboxResult`
* [ ] K8s backend: submit Job, watch status, stream logs, collect artifacts
* [ ] Resource quotas per user (CPU, memory, disk, max concurrent sandboxes)
* [ ] Job TTL cleanup + automatic retry on transient failures
* [ ] Backpressure: queue sandbox requests when at capacity, don't spawn unbounded

### 8.3 Sandbox contract (stable I/O interface)

* [ ] Standard dirs: `/input/request.json`, `/output/result.json`, `/output/artifacts/*`
* [ ] Tools must support `--json` mode or write `/output/result.json`
* [ ] Artifact handling: hash + size recorded, persist to object storage (S3/MinIO)

### 8.4 Security policies

* [ ] Non-root user inside sandbox
* [ ] Read-only base filesystem, `/tmp` as tmpfs
* [ ] Workspace mount optional (`/work`) — user's persistent workspace
* [ ] CPU/memory/pids/file limits enforced via cgroups or K8s resource limits
* [ ] Hard timeout kill (configurable per tool, default 60s)
* [ ] Network policies: deny by default, allowlist per tool category
* [ ] gVisor or seccomp profiles for additional kernel-level isolation

### 8.5 Event streaming integration

* [ ] Emit to Redis stream: `tool.started`, `tool.finished`, `tool.result`, `tool.log`
* [ ] `tool.log` chunks rate-limited to prevent flooding
* [ ] Large outputs: store in object store, emit reference URL in event

### 8.6 Scheduling (agent-initiated deferred actions)

* [ ] `scheduled_actions` table: action, args, scheduled_at, status, run_id
* [ ] Celery Beat executor: check due actions every minute, dispatch to sandbox
* [ ] Agent schedules via tool call: `scheduler.create(action, time)`
* [ ] Cancellation: `scheduler.cancel(action_id)`
* [ ] Audit trail: link scheduled action → tool run → run events

---

## Phase 9 — Agent autonomy + heartbeat

**Proactive agent behavior — the agent acts without being prompted.**

### 9.1 Heartbeat system

* [ ] Celery Beat task: runs every N minutes (configurable, default 30)
* [ ] Agent reads a "heartbeat checklist" (like OpenClaw's HEARTBEAT.md but stored in DB)
* [ ] Evaluates: any scheduled actions due? any failed runs to retry? any proactive tasks?
* [ ] If nothing to do: log `HEARTBEAT_OK`, suppress notification
* [ ] If action needed: execute tools, optionally notify user

### 9.2 Proactive behaviors

* [ ] Daily digest generation (summary of yesterday's activity)
* [ ] Failed run monitoring: auto-retry or alert
* [ ] Scheduled action execution
* [ ] Quiet hours + notification policies (don't wake the user at 3am)

### 9.3 Multi-step planning

* [ ] Agent can decompose complex requests into sub-tasks
* [ ] Sub-tasks tracked in `planned_steps` table
* [ ] Progress reported via SSE events: `plan.step_started`, `plan.step_completed`
* [ ] Human-in-the-loop checkpoints for critical steps

---

## Phase 10 — Observability (non-optional at 1M users)

### 10.1 Distributed tracing

* [ ] OpenTelemetry instrumentation: API → Celery → LLM → tools → sandbox
* [ ] Trace ID propagated through entire request lifecycle
* [ ] Spans: `http.request`, `run.generation`, `llm.call`, `tool.execution`, `sandbox.run`

### 10.2 Metrics (Prometheus)

* [ ] Request latency (p50, p95, p99)
* [ ] Run duration by provider
* [ ] Token usage (input, output, cached)
* [ ] Cache hit rate (LLM cache, embedding cache)
* [ ] Tool execution duration and failure rate
* [ ] Sandbox queue depth and wait time
* [ ] Memory retrieval latency (pgvector query time)
* [ ] Celery queue depth per queue
* [ ] Active WebSocket/SSE connections

### 10.3 Admin endpoints

* [ ] `GET /v1/admin/queue-depth` — Celery queue stats
* [ ] `GET /v1/admin/worker-health` — worker status and heartbeats
* [ ] `GET /v1/admin/run-trace/{run_id}` — full execution trace
* [ ] `GET /v1/admin/tool-runs/{run_id}` — tool executions for a run

### 10.4 Logging + alerting

* [ ] Structured JSON logs with trace_id correlation
* [ ] Log aggregation: Loki or ELK
* [ ] Alerting: dead-letter queue growth, error rate spikes, sandbox timeout rate
* [ ] Grafana dashboards for all metrics

---

## Phase 11 — Security hardening

### 11.1 API security

* [ ] Payload size limits (request body, file uploads)
* [ ] Enhanced API key system:
  * [ ] Multiple keys per user (name: "CLI", "Webapp", "Mobile")
  * [ ] Key scoping: read-only, read-write, admin, tool-execution
  * [ ] Optional expiry per key
  * [ ] Audit trail: last_used_at, last_used_ip, usage_count
  * [ ] Soft revoke (is_active flag)
* [ ] RBAC: role-based access control for multi-user deployments

### 11.2 Agent safety

* [ ] Prompt injection detection (input/output scanning)
* [ ] Tool call validation: schema enforcement before execution
* [ ] Skill security: review and signing for third-party skills
* [ ] Secrets redaction in all events, logs, and tool outputs
* [ ] Rate limiting per user per tool category

### 11.3 Data protection

* [ ] Encryption at rest (Postgres TDE or volume-level)
* [ ] Backup strategy: pg_dump + artifact snapshots to object storage
* [ ] Data export: `GET /v1/users/{id}/export` (GDPR-style)
* [ ] Soft-delete everywhere with configurable retention

---

## Phase 12 — Kubernetes deployment

### 12.1 Container strategy

| Component | Replicas | Scaling |
|-----------|----------|---------|
| **API** | 3+ | HPA on CPU/request count |
| **Celery workers (generation)** | Auto | HPA on queue depth |
| **Celery workers (embedding)** | Auto | HPA on queue depth |
| **Celery workers (tools)** | Auto | HPA on queue depth |
| **Celery Beat** | 1 (leader election) | N/A |
| **Sandbox Jobs** | 0-1000+ | Queue-based backpressure |

* [ ] Same Docker image, different entrypoints per component
* [ ] Health/readiness probes for each component
* [ ] Separate Celery queues: `generation`, `embedding`, `tools`, `default`

### 12.2 Helm chart

* [ ] Deployments: api, worker-generation, worker-embedding, worker-tools, beat
* [ ] Services: api (ClusterIP), api-external (LoadBalancer/Ingress)
* [ ] ConfigMaps + Secrets (env vars, API keys)
* [ ] HPA definitions per deployment
* [ ] PodDisruptionBudgets for zero-downtime deploys

### 12.3 Data layer — graceful scaling

> **⚠️ Start early — these are cheap now and painful to retrofit.**
> Assessed 2026-03-17: current hard ceiling is ~50K concurrent users.

**Config changes for immediate scale (no code changes, deploy-time only):**

```bash
# .env overrides for 10K → 50K users
DB_POOL_SIZE=50              # from 5 (current: 15 max connections)
DB_MAX_OVERFLOW=100          # from 10
REDIS_MAX_CONNECTIONS=200    # from 20
CELERY_WORKER_CONCURRENCY=32 # from 4
```

**Infrastructure changes for 50K → 1M users:**

* [ ] **PgBouncer**: Connection pooling in front of Postgres (**essential at 50K+ users** — async SQLAlchemy pool_size=5 exhausts at ~15 concurrent DB operations; PgBouncer provides 1000+ effective connections without touching Postgres `max_connections`)
* [ ] **Table partitioning**: `messages` and `run_events` partitioned by month (these tables grow unbounded; without partitioning, `VACUUM` and index maintenance become bottlenecks at 100M+ rows)
* [ ] **Postgres read replicas**: separate reads (context loading, search) from writes (message creation, events). Read traffic is 10-20x write traffic.
* [ ] **Redis Cluster**: Single Redis tops out at ~100K users (~7 GB). 3 nodes for 100K, 10+ nodes for 1M, Redis Cluster (200+ nodes, ~700 GB) for 10M. Stream sharding by `run_id` prefix.
* [ ] **Object storage**: S3/MinIO for artifacts, file uploads, large tool outputs
* [ ] **Composite index for retrieval**: `CREATE INDEX ON memory_items (user_id) WHERE embedding IS NOT NULL` — ensures pgvector filters by user before ANN scan (currently missing; critical at 50M+ memory items)

**Infrastructure changes for 1M → 10M users:**

* [ ] **SSE edge delivery**: CDN or edge proxy for SSE connections (1M concurrent SSE streams = ~430 Mbps bandwidth, requires load balancing across 100+ API instances)
* [ ] **Horizontal API scaling**: 1000+ API instances behind load balancer with HPA on connection count
* [ ] **Celery worker fleet**: 256+ workers with queue sharding (10+ queues by task type hash)
* [ ] **Database sharding**: messages/run_events sharded by user_id for write scalability

### 12.4 Sandbox in K8s

* [ ] Each sandbox run = short-lived K8s Job in isolated namespace
* [ ] Resource quotas per namespace (per-user limits)
* [ ] Network policies: deny-all default, allowlist per tool
* [ ] Artifact collection via shared PVC or direct S3 upload
* [ ] Job TTL controller for automatic cleanup
* [ ] Admission webhook: validate sandbox specs before creation

### 12.5 Production runtime

* [ ] DB migrations as Helm pre-upgrade hook (or init container)
* [ ] Rolling deploy with readiness gates
* [ ] Canary deployments for API changes
* [ ] GitOps: ArgoCD or Flux for declarative deployments

---

## Phase 13 — Webapp frontend

**React webapp that consumes the API — the super-agent UI.**

### 13.1 Core experience

* [ ] Chat interface with SSE streaming (extend existing admin playground)
* [ ] Tool execution visualization (live sandbox output, artifact preview)
* [ ] Memory browser: search, inspect, edit core/archival memory
* [ ] Skill management: install, configure, enable/disable skills
* [ ] Run inspector: full execution trace with tool calls and events

### 13.2 Agent configuration

* [ ] Core memory editor (like OpenClaw's SOUL.md but GUI)
* [ ] Tool permissions manager (per-tool toggle, approval workflows)
* [ ] Heartbeat/scheduled actions dashboard
* [ ] LLM provider configuration (model selection, local vs API)

### 13.3 Multi-agent support (future)

* [ ] Multiple agents per user, each with own skills/tools/memory
* [ ] Agent-to-agent messaging (delegation)
* [ ] Shared memory spaces between agents

---

## Architecture evolution

**Current structure (as of Phase 6.3 / 7.0):**

```
services/
├── auth/            # User authentication (users.py)
├── embedding/       # Embedding providers + selector (base, providers, selector)
├── llm/             # LLM providers + selector (base, providers, selector)
├── memory/          # Core memory, retrieval, packer, tools (core, retrieval, packer, tools)
├── redis/           # Client, cache, events, memory, ratelimit
└── runs/            # Generator, locking, cleanup (generator, lock, cleanup)

db/models/           # Already split into individual files ✅
├── base.py          # Base model class
├── user.py
├── thread.py
├── message.py
├── run.py
├── memory.py        # MemoryItem (pgvector)
└── core_memory.py   # CoreMemoryEntry
```

**Next restructuring (when Phase 7.1 begins):**

```
services/
├── ...existing...
├── tools/           # Phase 7: registry, execution, skills
│   ├── registry.py  # Tool table CRUD + discovery
│   ├── executor.py  # Generic tool execution + caching
│   ├── skills.py    # Skill table CRUD + on-demand loading
│   └── builtin/     # Built-in tool implementations
│       ├── memory.py    # Migrated from memory/tools.py
│       ├── web.py       # web_search, etc.
│       └── scheduler.py # scheduling tools
├── sandbox/         # Phase 8: executor, backends, policies
└── context/         # Token budgeting (when skills make prompts large)
```

**Database at scale (Phase 12 prep):**

```
db/
├── models/          # Already split ✅
│   ├── ...existing...
│   ├── tool.py      # Phase 7: tools + tool_runs
│   ├── skill.py     # Phase 7: skills
│   └── sandbox.py   # Phase 8: sandbox specs
└── partitions/      # Phase 12: table partitioning for messages, events
```

**`generator.py` is 999 lines.** When Phase 7.1 lands, extract:
- Tool execution loop → `services/tools/executor.py`
- Context assembly is already extracted → `services/memory/packer.py` ✅
- Streaming + thinking filter → consider `services/runs/streaming.py`
