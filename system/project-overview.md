---
description: High-level overview of the nicks-agent project — what it is, what it does, and key characteristics.
---

# Nick's API — Project Overview

**Repo**: `NicolasQueiroga/nicks-agent` (GitHub)
**Version**: 0.6.1 (as of 2026-03-08)
**License**: MIT
**Author**: Nicolas Queiroga

## What It Is

A **local-first, production-grade chat backend** built with:
- **FastAPI** (Python async web framework)
- **PostgreSQL + pgvector** (durable storage with vector search capability)
- **Redis** (streaming, caching, rate limiting, short-term memory)
- **Celery** (optional background task workers)
- **React + Vite** (admin dashboard)

The core concept is a simple chat API where users send messages to their "main thread" and get AI responses. Designed as a personal/hobby project that demonstrates production patterns.

## Core Concepts

- **Eternal conversation**: Each user has one persistent "main thread" — no thread management needed
- **Simple API**: `POST /v1/messages` + `GET /v1/runs/{id}/events` for streaming
- **Local-first LLM**: Ollama/LM Studio/vLLM primary, OpenAI fallback, stub if nothing configured
- **UUIDv7**: Time-ordered IDs for natural chronological sorting
- **Run lifecycle**: Every message creates a Run (queued → running → completed/failed/cancelled)

## Key Technical Characteristics

- Python 3.14+ (uses stdlib `uuid7()`)
- Fully async end-to-end (FastAPI, SQLAlchemy async, Redis async)
- `uv` for dependency management
- Structured JSON logging with request IDs
- Conventional Commits + release-please for automated releases
- Docker Compose for local dev (postgres + redis containers)
- **Event durability**: Terminal run events persisted to DB; Redis stream has DB fallback for replay
- **Soft deletes**: Runs have `deleted_at` field; `prune_old_runs` Celery Beat task runs daily
- **Run-centric admin UX**: Event timeline visualization, run status badges on messages
- **Hierarchical memory**: pgvector semantic retrieval, core memory CRUD, tool-calling loop (Phase 6 in progress)
- **Reasoning models**: Qwen3-8B local via MLX (port 8100), GPT-5 mini fallback; `halt` block stripping

## Repository Layout

```
nicks-agent/
├── src/app/          # Python backend source
│   ├── api/          # FastAPI routes, deps, middleware
│   ├── core/         # Config, logging, security, JSON
│   ├── db/           # SQLAlchemy models, session
│   ├── schemas/      # Pydantic API schemas
│   ├── services/     # Business logic (LLM, Redis, chat_runner)
│   └── worker/       # Celery app and tasks
├── web/              # React + Vite admin dashboard
├── tests/            # pytest test suite
├── alembic/          # Database migrations
├── priv/             # Postman collection
├── Dockerfile
├── docker-compose.yml
├── Makefile
├── pyproject.toml
└── TODO.md           # Full phased development roadmap
```
