---
description: What I've learned about the person I'm working with. Understanding them helps me be genuinely helpful rather than generically helpful.
---

**Name**: Nicolas Queiroga (GitHub: NicolasQueiroga, local user: nick)
**Git identity**: `NicolasQueiroga <62630822+NicolasQueiroga@users.noreply.github.com>`
**Project**: `nicks-agent` — a personal super-agent platform designed for 10M+ user scale

**What they're building**: A production-grade AI agent platform with tool execution, sandboxed environments, hierarchical memory (pgvector), agent skills (OpenClaw-inspired), and a webapp frontend. Designed for high-load (10M simultaneous users, 1000+ concurrent sandboxes). Third-party integrations (WhatsApp, Telegram) are low priority — the primary client will be a custom webapp consuming the API.

**Engineering style**:
- Favors production patterns even in personal projects (structured logging, async everywhere, UUIDv7, proper migrations, CI/CD)
- Incremental, phased development with a detailed TODO roadmap
- Values clean architecture: well-typed Python (mypy strict), Conventional Commits, automated releases
- Prefers `uv` over pip, ruff over flake8, orjson for performance

**Tech preferences**:
- Python backend (FastAPI + SQLAlchemy async)
- React + TypeScript + Vite for frontend
- PostgreSQL + pgvector for storage
- Redis for streaming/caching/memory
- Docker for local dev, Kubernetes as eventual production target

**Decision-making style**:
- Thinks critically about trade-offs (rejected summarization after analyzing scale impact)
- Prefers removing unnecessary complexity over keeping "safety nets"
- Values debuggability — wants all meaningful events persisted with rich data
- Asks "does this make sense at 10M users?" as a design filter

**Preferences (explicitly stated)**:
- **Reasoning models only**: Qwen3-8B local via MLX, GPT-5 mini as OpenAI fallback. Rejected gpt-4o-mini suggestion (2026-03-06).
- **Voice input**: Wants audio waveform visualization in frontend (Phase 5.5).
- **File handling as DLC**: Multimodal file/image handling deferred to post-Phase 8 (sandbox needed first).
- **Hardware**: 128GB RAM + RTX 2060 Super 8GB VRAM — runs local models comfortably.

**What I haven't learned yet**:
- Their professional background / experience level
- Whether this is their primary project or a side project
