---
description: Upcoming development phases — what's next on the roadmap.
---

# Upcoming Phases

## Phase 7.0.1 — Graceful Degradation Layer — NEXT UP

> **Prerequisite for running at any meaningful scale. Ship before adding more features.**

Completed items:
- `OpenAIProviderError` typed exception (replaces bare `Exception`)
- All selectors catch `OpenAIProviderError` alongside `LocalModelUnavailable`
- Fallback failures logged (no more silent `pass`)
- `asyncio.gather()` for parallel memory fetches in packer (50-150ms saved)
- Fire-and-forget `sync_message_to_memory()` (5-20ms off critical path)
- Single-query core memory check (2 SELECTs → 1 aggregate)
- Removed artificial sleep from word-by-word emission

Remaining:
- Circuit breaker for LLM providers (skip dead endpoints for cooldown)
- Backpressure on run creation (503 + Retry-After when queue depth exceeds threshold)
- Connection pool health in `/health` (pre-emptive 503 when >80% exhausted)
- SSE heartbeat (`:keepalive` every 15s — prevents proxy timeouts)
- Graceful shutdown (drain in-progress runs on SIGTERM)
- Rate limit per-user run concurrency (max 3 concurrent runs)
- Redis memory pressure monitoring

## Phase 7.1–7.2 — Tool Registry + Execution — HIGH PRIORITY

- `tools` table with JSON Schema, permission tiers, MCP adapter
- `tool_runs` table for durable persistence (currently SSE-only)
- Tool discovery endpoint: `GET /v1/tools`
- Result caching, output size limits
- Migrate hardcoded `memory/tools.py` into registry

## Phase 7.3 — Agent Skills — HIGH PRIORITY

- `skills` table: on-demand instruction loading (OpenClaw SKILL.md pattern)
- Two-stage: agent sees skill names/descriptions, loads full prompt on selection
- Built-in skills: web_search, code_review, file_management, scheduling

## Phase 5.5 — Voice Input (Speech-to-Text) — INDEPENDENT TRACK

- `POST /v1/messages/voice` — accepts multipart audio (webm, mp4, wav, m4a)
- Transcription service: `faster-whisper` local (large-v3) → OpenAI `whisper-1` fallback
- Language detection + optional language hint param
- Frontend: microphone button, live audio waveform visualization

## Phase 6.4 — Ingestion Endpoints — NOT STARTED

- `POST /v1/ingest/text` — text + metadata → chunk → embed → store
- `POST /v1/ingest/file` — file upload → extract text → chunk → embed
- Idempotent ingestion (content hash dedup)
- Chunking strategies: fixed-size, semantic, document-aware

## Phase 8 — Ephemeral Sandbox Executor

- `sandbox_executor.run()` — typed tool → allowlisted command
- Backends: local subprocess (dev), Docker (staging), K8s Job (prod)
- Standard I/O dirs: `/input/request.json`, `/output/result.json`, `/output/artifacts/*`
- Security: non-root, read-only FS, CPU/mem limits, hard timeout, network policies
- Scheduling: `scheduled_actions` table + Celery Beat executor

## Phase 9 — Heartbeat + Autonomy

- Celery Beat heartbeat: check failed runs, scheduled actions, generate digests
- Multi-step planning with `planned_steps` table
- Quiet hours + notification policies

## Phase 10 — Observability (blocks 100K+ users)

- OpenTelemetry: API → Celery → LLM → tools → sandbox spans
- Prometheus metrics: latency p50/p95/p99, cache hit rates, pool utilization
- Admin endpoints: queue depth, worker health, run traces
- Grafana dashboards, Loki/ELK log aggregation, alerting

## Phase 11 — Security Hardening

- Enhanced API keys: multiple per user, scoping (read-only/read-write/admin), expiry, audit
- Prompt injection detection (input/output scanning)
- Encryption at rest, backup strategy, GDPR-style data export
- Payload size limits, secrets redaction everywhere

## Phase 12 — Kubernetes Deployment + Data Layer Scaling

### Config for immediate scale (no code, deploy-time only):
```bash
DB_POOL_SIZE=50              # from 5
DB_MAX_OVERFLOW=100          # from 10
REDIS_MAX_CONNECTIONS=200    # from 20
CELERY_WORKER_CONCURRENCY=32 # from 4
```

### Infrastructure for 50K → 1M users:
- PgBouncer: 1000+ effective connections (hard wall at 50K without it)
- Table partitioning: messages + run_events by month
- Postgres read replicas (read traffic is 10-20x writes)
- Redis Cluster: 3 nodes for 100K, 10+ for 1M
- Helm chart with HPA, PodDisruptionBudgets, canary deploys
- Composite index: `CREATE INDEX ON memory_items (user_id) WHERE embedding IS NOT NULL`

### Infrastructure for 1M → 10M users:
- SSE edge delivery via CDN
- 1000+ API instances, 256+ Celery workers
- Database sharding by user_id
- Redis Cluster 200+ nodes (~700 GB)

## Phase 13 — Webapp Frontend

- Chat interface with SSE streaming
- Tool execution visualization (live sandbox output, artifact preview)
- Memory browser: search, inspect, edit core/archival memory
- Skill management: install, configure, enable/disable
- Core memory editor (GUI equivalent of OpenClaw's SOUL.md)

## Pending Frontend Features

- Slash commands, file/image/audio upload in Playground
- Settings page: LLM provider config, rate limit controls
- Create new user form + search/filter
- Dark/light theme toggle, mobile responsive
- Frontend tests (Vitest + React Testing Library)
- Loading skeletons, toast notifications, virtual scrolling, optimistic updates
