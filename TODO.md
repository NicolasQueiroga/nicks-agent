Here’s the updated **production-heavyweight TODO**, with the **ephemeral sandbox executor spec appended** and the roadmap adjusted to **Celery** + a final **Kubernetes deployment** step.

---

## Phase 0 — Repo + DevEx foundation

* [ ] `uv` setup: `pyproject.toml`, `uv sync`, `uv lock`
* [ ] `ruff` + `mypy` + `pytest` + `pre-commit`
* [ ] Docker: `Dockerfile`, `.dockerignore`, `docker-compose.yml` (pgvector + redis)
* [ ] Config via `pydantic-settings` + `.env.example`
* [ ] Structured logging (JSON), request_id correlation, secret redaction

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
* [x] One active run per thread:

  * [x] Redis lock: `lock:thread:{thread_id}:run`
  * [x] Policy: cancel-previous (new message cancels in-progress run)
* [x] Run cancellation:

  * [x] `POST /v1/runs/{run_id}/cancel`
  * [x] cancel flag stored in Redis and checked in generation loop
  * [x] emit `run.cancelled`
* [x] Retry policy for transient failures:

  * [x] retry count metadata
  * [x] backoff rules
  * [x] “retry run” endpoint (`POST /v1/runs/{id}/retry`)

---

## Phase 2.5 — Admin Dashboard ✅

**React + TypeScript + Vite admin interface for managing the API.**

### Core Features
* [x] Authentication & onboarding flow
* [x] First admin user creation with `is_admin` flag
* [x] Dashboard with overview stats
* [x] Users page with hierarchical navigation (Users → Threads → Chat)
* [x] Runs page with table layout, status tabs, time filters
* [x] Playground with SSE streaming and markdown rendering
* [x] URL-based state for shareable deep links
* [x] Promote/demote admin UI

### Run-Centric Dashboard (Scalable for 10M+ users)
* [x] Server-side `/v1/runs/stats` endpoint for efficient aggregation
* [x] Table view with status tabs and counts
* [x] Time range filters (1h, 24h, 7d, 30d, all)
* [x] Jump to chat context (click run → navigate to message)
* [x] Smart auto-expand: Failed/cancelled runs expand automatically
* [x] Event timeline visualization
* [x] Run retry/cancel actions from chat view

### Performance & Code Quality
* [x] Code splitting with lazy loading (reduced bundle from 531KB to 307KB)
* [x] Error boundaries for critical sections
* [x] React Query with optimized staleTime settings
* [x] Admin API key bypasses rate limiting
* [x] Message pagination (50 per page)

### Backend Improvements
* [x] Added `user_id` to RunResponse for instant navigation
* [x] Cancelled runs store `message_id` for consistent navigation
* [x] Migration to backfill `message_id` for existing cancelled runs
* [x] Tests for `/v1/runs/stats` endpoint

### UX Polish & Bug Fixes
* [x] Copy button feedback (checkmark + "Copied!" state)
* [x] Fix infinite loading on empty threads
* [x] User message text color in dark mode
* [x] Event timeline filter labels (no duplicates)

**Pending:**
* [ ] Slash commands, file/image/audio upload
* [ ] Settings page for LLM provider config
* [ ] Frontend tests (Vitest + React Testing Library)

See `web/TODO.md` for detailed frontend roadmap.

---

## Phase 2.6 — Python 3.14 + UUIDv7 Migration ✅

**Upgraded to Python 3.14 for stdlib UUIDv7 support.**

* [x] Upgrade from Python 3.12 to 3.14
* [x] Replace `uuid4()` with `uuid7()` across all models (Users, Threads, Messages, Runs, RunEvents)
* [x] Message ordering now uses `ORDER BY id` (UUIDv7 = natural chronological order)
* [x] Removed `uuid7` third-party package (using stdlib)

**Benefits:**
- Time-ordered UUIDs: Messages sort correctly even with same-second timestamps
- Better B-tree index performance (sequential inserts vs random)
- Natural sorting: `ORDER BY id` gives chronological order
- RFC 9562 compliant (official IETF standard)

---

## Phase 2.7 — SQLAlchemy Async Fixes ✅

**Fixed greenlet errors in async SQLAlchemy operations.**

* [x] Use `contains_eager()` when joining Thread in runs list (avoids duplicate JOINs)
* [x] Refresh user after `update_last_seen()` to prevent expired attribute access
* [x] Proper eager loading patterns for relationships

---

## Phase 3 — Celery migration (API thin, workers do the work) ✅

**Replace in-process asyncio background generation with Celery tasks.**

* [x] Celery setup (Redis broker; results optional)
* [x] Task: `generate_run(run_id)`

  * [x] updates run status
  * [x] emits token events to Redis stream
  * [x] persists assistant message to Postgres
* [x] API responsibilities:

  * [x] enqueue Celery task
  * [x] SSE streams from Redis stream
* [x] Worker reliability:

  * [x] retries/backoff
  * [ ] dead-letter strategy (or failed state + alert)
  * [x] task time limits (hard + soft)

**Notes:**
- Toggle with `USE_CELERY=true` environment variable
- Worker: `make worker` or `docker compose --profile worker up`
- Beat scheduler: `make beat` or `docker compose --profile beat up`
- Monitoring: `make flower` (port 5555)

---

## Phase 4 — Event durability + replay

* [ ] Persist key events into Postgres `run_events` (or all events)
* [ ] SSE “auto replay”:

  * [ ] from Redis if available
  * [ ] fallback to DB if stream trimmed/expired
* [ ] Retention policy:

  * [ ] Redis stream MAXLEN and TTL
  * [ ] DB prune job (Celery beat) for old events/runs

---

## Phase 5 — Context manager (prompt reduction + speed)

* [ ] Rolling thread summary:

  * [ ] add `threads.summary` (or separate table)
  * [ ] Celery job updates summary every N messages
* [ ] Token budgeting + packing:

  * [ ] enforce max input tokens
  * [ ] deterministic truncation policy
* [ ] Tool/output compression foundation:

  * [ ] store full tool outputs in DB/files
  * [ ] create digest for prompt inclusion

---

## Phase 6 — Real memory with pgvector

* [ ] Embeddings pipeline (Celery):

  * [ ] embed messages and store in `memory_items`
  * [ ] cache embeddings by hash in Redis
* [ ] Retrieval:

  * [ ] top-k semantic recall per user message
  * [ ] “prompt packer” includes minimal spans
* [ ] Ingestion endpoints:

  * [ ] `/v1/ingest/text`
  * [ ] `/v1/ingest/file` (optional)
  * [ ] chunking + metadata + idempotent ingestion

---

## Phase 7 — Tool system + safety policy (agent-grade)

* [ ] Tool registry:

  * [ ] strict Pydantic schemas per tool
  * [ ] tool allowlist and permission tiers
* [ ] Tool persistence:

  * [ ] `tool_runs` table (inputs/outputs/timing/error)
  * [ ] tool events emitted to run stream (`tool.started`, `tool.finished`, `tool.result`)
* [ ] SSRF/network protection:

  * [ ] deny private ranges by default
  * [ ] allowlist exceptions per tool category
* [ ] Guardrails:

  * [ ] timeouts everywhere
  * [ ] max output sizes
  * [ ] secrets redaction

---

## Phase 8 — Ephemeral sandbox executor (your CLI runs here)

This is the “contract” layer that makes your future C CLI plug-in cleanly.

### 8.1 Sandbox Executor service/module

* [ ] `sandbox_executor.run()` (server-side)

  * [ ] input: tool_name + typed args (NOT raw commands from model)
  * [ ] resolves to allowlisted command + args
  * [ ] runs in an ephemeral container/process sandbox
  * [ ] returns `ToolResult { ok, exit_code, stdout, stderr, json, artifacts, duration }`
* [ ] Default policies:

  * [ ] non-root user
  * [ ] read-only base filesystem
  * [ ] workspace mount optional (`/work`)
  * [ ] `/tmp` as tmpfs
  * [ ] CPU/mem/pids/file limits
  * [ ] hard timeout kill

### 8.2 I/O contract inside sandbox (stable interface)

* [ ] Standard dirs:

  * [ ] `/input/request.json`
  * [ ] `/output/result.json`
  * [ ] `/output/artifacts/*`
* [ ] Require tools to support `--json` or write `/output/result.json`
* [ ] Artifact handling:

  * [ ] hash + size recorded
  * [ ] persist artifacts (filesystem or object store later)

### 8.3 Event streaming integration

* [ ] Emit these into Redis stream:

  * [ ] `tool.started`
  * [ ] `tool.finished`
  * [ ] `tool.result` (summary + parsed json, not huge blobs)
  * [ ] optional `tool.log` chunks (rate-limited)

### 8.4 “Typed tool wrappers” (tool composition)

* [ ] Tools like `garden.schedule_irrigation(...)` map to a sandbox command
* [ ] Agent never calls arbitrary `sandbox.exec`; it calls typed tools only
* [ ] Store the resolved command and args in `tool_runs` for auditability

### 8.5 Scheduling (important for sunrise irrigation example)

Choose one (recommended is DB + worker):

* [ ] `scheduled_actions` table + Celery Beat executor

  * [ ] agent schedules action
  * [ ] Celery executes at the time (calls sandbox CLI)
    OR
* [ ] CLI owns scheduling and persists independently (still log back into DB)

---

## Phase 9 — Heartbeat + autonomy (optional but “product-grade agent”)

* [ ] Celery Beat heartbeat:

  * [ ] check failed runs
  * [ ] check scheduled actions
  * [ ] generate periodic summary/digest
* [ ] quiet hours + notification policies

---

## Phase 10 — Observability & operations

* [ ] Metrics:

  * [ ] request latency
  * [ ] run duration
  * [ ] token counts
  * [ ] cache hit rate
  * [ ] tool execution durations/failures
* [ ] Tracing (optional): OpenTelemetry
* [ ] Admin endpoints:

  * [ ] inspect run trace
  * [ ] inspect tool runs
  * [ ] inspect queue depth / worker health

---

## Phase 11 — Security hardening (even on Tailscale)

* [ ] payload size limits
* [ ] Enhanced API key system:

  * [ ] Multiple keys per user (name: "WhatsApp Bot", "CLI", etc.)
  * [ ] Optional expiry per key
  * [ ] Key scoping (read-only, read-write, admin)
  * [ ] Audit trail (last_used_at, last_used_ip)
  * [ ] Soft revoke (is_active flag)
* [ ] secrets redaction in events/logs/tool outputs
* [ ] backup/export:

  * [ ] pg dumps
  * [ ] workspace/artifacts backups

---

## Phase 12 — Kubernetes deployment (last major step)

### 12.1 Containerization and separation

* [ ] Separate images (or same image, different entrypoints):

  * [ ] API deployment
  * [ ] Celery worker deployment
  * [ ] Celery beat deployment
  * [ ] (optional) sandbox runner as separate job executor pattern
* [ ] Health/readiness probes for each component

### 12.2 K8s manifests/Helm

* [ ] Helm chart or Kustomize:

  * [ ] Deployments: api, worker, beat
  * [ ] Services: api
  * [ ] ConfigMaps + Secrets
  * [ ] Ingress (optional; if Tailscale-only, can be internal)
* [ ] Resources:

  * [ ] requests/limits for CPU/mem
  * [ ] HPA (optional)
* [ ] Storage:

  * [ ] Postgres: managed service or StatefulSet
  * [ ] Redis: managed or StatefulSet
  * [ ] workspace/artifacts: PVC or object storage (MinIO/S3)

### 12.3 Sandbox in Kubernetes (important design choice)

Pick an execution model:

**A) In-worker sandbox (simpler)**

* Worker runs containerized command execution via local runtime (less ideal in k8s)

**B) Kubernetes Jobs per tool run (best isolation)**

* Each sandbox tool run becomes a short-lived K8s Job
* Strong isolation + resource limits
* Worker submits Job, watches status, collects logs/artifacts
* Emit events as the Job progresses

Add TODOs:

* [ ] implement “sandbox run = k8s job” backend
* [ ] artifact collection strategy (PVC or object store)
* [ ] job TTL cleanup + retries

### 12.4 Production runtime concerns

* [ ] DB migrations job (initContainer or helm hook)
* [ ] rolling deploy strategy
* [ ] log aggregation (Loki/ELK) optional
* [ ] metrics stack (Prometheus/Grafana) optional

---

## Architecture Refactoring (when needed)

**Current structure is fine for now.** Refactor when:

* [ ] `models.py` exceeds 500 lines → Split into `db/models/` directory
* [ ] Adding tools system (Phase 7) → Create `services/tools/` directory
* [ ] Adding memory/RAG (Phase 6) → Create `services/memory/` directory
* [ ] Redis files become hard to manage → Group into `services/redis/` directory

**Recommended future structure:**
```
services/
├── redis/           # Group all Redis services
│   ├── client.py
│   ├── cache.py
│   ├── events.py
│   ├── memory.py
│   └── ratelimit.py
├── llm/             # Already good
├── runs/            # Group run-related (runner, locking, cancellation)
├── tools/           # Future: tool execution
└── memory/          # Future: pgvector RAG
```

---

If you want, I can also rewrite this TODO into a **GitHub Issues structure** (epics → stories) or a **Notion-style roadmap** with acceptance criteria per item.
