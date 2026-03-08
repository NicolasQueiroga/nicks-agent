# Nick's Agent — Production Roadmap

> Personal super-agent platform: tool execution, sandboxed environments,
> hierarchical memory, agent skills, and a webapp frontend.
> Designed for **10M+ simultaneous users** and **1000+ concurrent sandbox executions**.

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

### 6.3 Memory tiers (Letta/OpenClaw-inspired)

| Tier | Description | Storage | Injection |
|------|-------------|---------|-----------|
| **Core memory** | Always-in-context facts (name, prefs, active projects) | `user_core_memory` table (structured key-value) | Prepended as system message every run |
| **Recall memory** | Searchable message history | `memory_items` (pgvector HNSW) | Top-k semantic recall per user message |
| **Archival memory** | Long-term explicit facts ("remember this") | `memory_items` with `type='archival'` | Retrieved on demand via memory tools |

* [ ] `user_core_memory` table: user_id, key, value, updated_at
* [ ] Core memory CRUD endpoints: `GET/PUT /v1/users/{id}/core-memory`
* [ ] Agent can self-update core memory via tool calls
* [ ] HNSW index on `memory_items.embedding` (ivfflat for < 1M rows, HNSW for scale)
* [ ] Prompt packer: inject summary of recalled memories, not raw chunks

### 6.3 Retrieval

* [ ] Top-k semantic recall per user message (configurable k, default 5)
* [ ] Hybrid search: vector similarity + keyword (for exact matches like dates, IDs)
* [ ] Relevance scoring and deduplication before injection
* [ ] Token-aware packing: retrieved memories compete with message history for budget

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

### 6.5 Memory tools (agent-callable)

* [ ] `memory.search(query)` — semantic search across recall + archival
* [ ] `memory.remember(fact)` — store to archival memory
* [ ] `memory.update_core(key, value)` — update core memory
* [ ] `memory.forget(memory_id)` — soft-delete a memory item

---

## Phase 7 — Tool system + agent skills

**The agent's hands. Typed, permissioned, auditable tool execution
with an on-demand skill system inspired by OpenClaw.**

### 7.0 Agentic generation loop (ReAct via function calling)

**This is the core architectural change that makes the system an agent.**
The single LLM call in `chat_runner.py` becomes an iterative loop using the
OpenAI function calling protocol — natively supported by Qwen3 via MLX/vLLM and
by the OpenAI fallback provider.

**Model strategy — reasoning models only:**

| Priority | Provider | Model | Reasoning | Function calling | Notes |
|----------|----------|-------|-----------|-----------------|-------|
| 1 | Local (MLX/vLLM) | `Qwen/Qwen3-4B` | ✅ Thinking mode | ✅ Native | Free, private, ~2GB VRAM (4-bit) |
| 2 | OpenAI | `gpt-5-mini` | ✅ Native | ✅ Native | Fallback — cost per token |
| 3 | Stub | — | ✅ Simulated | ✅ Simulated | Tests only |

**Why reasoning models:**
- Tool orchestration is a planning problem — the agent must decide which tools to call, in what order, and when to stop
- Reasoning models handle multi-signal aggregation (combining noisy, heterogeneous inputs) significantly better than instruct-only models
- The internal reasoning trace is a natural audit log for debugging incorrect tool decisions
- Qwen3's thinking mode can be toggled per-request — enable for complex multi-tool runs, disable for simple one-shot replies (latency trade-off)

**Handling the internal reasoning trace (Qwen3 `<think>` blocks):**
- Internal chain-of-thought is **never** exposed directly to users
- `<think>...</think>` content is stripped from the user-facing response stream
- Optionally stored as `run_events` entry with type `run.thinking` (internal, admin-only visibility)
- GPT-5 mini reasoning tokens are opaque by default — no special handling needed

**The loop (`chat_runner.py`):**

```python
messages = build_context(thread)  # core memory + short-term + recalled memories
for iteration in range(max_iterations):  # default: 10
    response = await llm.chat_with_tools(messages, available_tools)
    # strip <think>...</think> from user-facing content; optionally persist as internal event
    if not response.tool_calls:
        break  # final answer — stream visible tokens to user via SSE
    for tool_call in response.tool_calls:
        emit_event("tool.started", tool_call)
        result = await tool_registry.execute(tool_call)
        emit_event("tool.finished", result)
        messages.append(tool_result_message(tool_call, result))
# iteration limit hit → emit run.iteration_limit, return best available partial response
```

**Reasoning output design:**
- The model reasons internally; the user sees: streamed final answer + short rationale (1–3 sentences)
- Each tool call + result pair is persisted to `tool_runs` and emitted to the SSE stream — this is the auditable trace
- Deterministic rules (threshold checks, schema validation) live in code, not in the LLM
- `dangerous` tier tools pause the loop and emit `tool.approval_required` — client must confirm before execution resumes

**SSE event sequence for a multi-tool run:**

```
run.started
run.thinking        {\"summary\": \"...\", \"index\": N, \"word_count\": N} (internal; full trace ephemeral/SSE-only)
tool.started        {"name": "read_soil_humidity", "args": {...}}
tool.finished       {"result": {"value": 18, "unit": "%"}, "duration_ms": 42}
tool.started        {"name": "get_forecast", "args": {...}}
tool.finished       {"result": {...}, "duration_ms": 310}
assistant.token     (final answer streamed, thinking stripped)
assistant.completed
run.completed
```

**LLM provider changes required:**

* [ ] Add `chat_with_tools(messages, tools) → ToolCallResponse | TextResponse` to `LLMProvider` ABC
* [ ] Implement in `LocalLLMProvider`: Ollama `/api/chat` with `tools` param + `think` toggle (env: `LOCAL_LLM_THINKING=true`)
* [ ] Implement in `OpenAIProvider`: standard function calling (already supported)
* [ ] Implement in `StubProvider`: simulate tool calls for testing
* [x] Strip `<think>...</think>` blocks from streamed output; persist summary as `run.thinking` event (see Phase 6.2 ✅)
* [ ] `LOCAL_LLM_THINKING` env var (default: `true`) — toggles Qwen3 thinking mode per-request; disable for simple conversational turns to reduce latency, enable for complex multi-tool chains where reasoning depth matters
* [ ] `AGENT_MAX_ITERATIONS` env var (default: `10`) — guard against infinite loops
* [ ] On limit reached: emit `run.iteration_limit` event, return best available partial response

### 7.1 Tool registry

* [ ] `tools` table: name, description, JSON Schema (params + return), category, permission_tier
* [ ] Tool discovery endpoint: `GET /v1/tools` (agent reads this to know what's available)
* [ ] Permission tiers: `safe` (read-only), `standard` (write), `dangerous` (system, network)
* [ ] Per-user tool allowlists (not every user gets every tool)
* [ ] MCP (Model Context Protocol) adapter: connect external MCP servers as tool sources

### 7.2 Tool execution + persistence

* [ ] `tool_runs` table: tool_name, input_params, output, duration_ms, error, run_id
* [ ] Tool events emitted to Redis stream: `tool.started`, `tool.finished`, `tool.result`
* [ ] Result caching: identical tool calls within TTL return cached result
* [ ] Output size limits: truncate large outputs, store full result in DB/object store

### 7.3 Agent skills (on-demand instruction loading)

* [ ] `skills` table: name, description, prompt (markdown), tools_required, category
* [ ] Skills are NOT always in context — agent loads them on demand (like OpenClaw's SKILL.md)
* [ ] Skill prompt injected into context only when the agent decides it's relevant
* [ ] Skill CRUD endpoints: `GET/POST/PUT/DELETE /v1/skills`
* [ ] Built-in skills: web_search, code_review, file_management, scheduling
* [ ] Skill composition: a skill can require other skills/tools as dependencies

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

## Phase 10 — Observability (non-optional at 10M users)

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
* [ ] Memory retrieval latency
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

### 12.3 Data layer

* [ ] **Postgres**: Managed service (RDS, CloudNativePG) with read replicas
* [ ] **PgBouncer**: Connection pooling in front of Postgres (essential at 10M users)
* [ ] **Redis**: Redis Cluster or managed (ElastiCache) with persistence
* [ ] **Object storage**: S3/MinIO for artifacts, file uploads, large tool outputs
* [ ] Table partitioning: `messages` and `run_events` partitioned by month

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

**Current structure works through Phase 5. Restructure as needed:**

```
services/
├── redis/           # Client, cache, events, ratelimit
├── llm/             # Provider abstraction (already exists)
├── runs/            # Runner, locking, cancellation
├── memory/          # Phase 6: embedding, retrieval, core memory
├── tools/           # Phase 7: registry, execution, skills
├── sandbox/         # Phase 8: executor, backends, policies
└── context/         # Token budgeting, prompt packing, memory injection
```

**Database at scale:**
```
db/
├── models/          # Split when models.py > 500 lines
│   ├── user.py
│   ├── thread.py
│   ├── message.py
│   ├── run.py
│   ├── memory.py
│   ├── tool.py
│   └── sandbox.py
└── partitions/      # Table partitioning for messages, events
```
