# Nick's API - Makefile
# Run `make help` to see all available commands

.PHONY: help dev dev-celery setup run up down ps logs wait-healthy \
        migrate migrate-new migrate-down migrate-reset db-shell redis-cli \
        ci fix test test-v test-cov \
        worker worker-dev beat flower \
        web web-build web-preview \
        seed-test \
        clean nuke \
        _ensure-env _ensure-deps

# Colors
CYAN := \033[36m
GREEN := \033[32m
YELLOW := \033[33m
RESET := \033[0m

# Default shell
SHELL := /bin/bash

##@ Help
help: ## Show this help
	@awk 'BEGIN {FS = ":.*##"; printf "\n${CYAN}Usage:${RESET}\n  make ${GREEN}<target>${RESET}\n"} \
		/^[a-zA-Z_-]+:.*?##/ { printf "  ${GREEN}%-15s${RESET} %s\n", $$1, $$2 } \
		/^##@/ { printf "\n${CYAN}%s${RESET}\n", substr($$0, 5) }' $(MAKEFILE_LIST)

##@ Quick Start
setup: _ensure-env _ensure-deps up wait-healthy migrate ## First-time setup (from zero to ready)
	@echo ""
	@echo "${GREEN}✓ Setup complete!${RESET}"
	@echo ""
	@echo "Next steps:"
	@echo "  • Dev mode (asyncio):  make dev"
	@echo "  • Dev mode (Celery):   make dev-celery"
	@echo "  • Web dashboard:       make web"

dev: _ensure-env _ensure-deps up wait-healthy migrate ## Start dev server (asyncio mode, from zero)
	@echo "${GREEN}Starting API server (asyncio mode)...${RESET}"
	USE_CELERY=false uv run uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

dev-celery: _ensure-env _ensure-deps up wait-healthy migrate ## Start dev server + worker + beat (all in one terminal)
	@echo "${GREEN}Starting API + Celery worker + beat...${RESET}"
	@echo "${YELLOW}Press Ctrl+C to stop all processes${RESET}"
	@trap 'kill 0' EXIT; \
	uv run celery -A app.worker.celery_app worker --loglevel=info -Q default,generation,embedding,subagents,subagents,subagents & \
	uv run celery -A app.worker.celery_app beat --loglevel=info & \
	USE_CELERY=true uv run uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

run: ## Just run the API server (assumes services already running)
	uv run uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

##@ Code Quality
ci: ## Fix lint/format, then verify + test (the only command you need before pushing)
	@echo "${CYAN}[1/4] Auto-fixing lint + format...${RESET}"
	@uv run ruff check src/ tests/ --fix
	@uv run ruff format src/ tests/
	@echo "${CYAN}[2/4] Verifying no changes needed...${RESET}"
	@uv run ruff format --check src/ tests/
	@uv run ruff check src/ tests/
	@echo "${CYAN}[3/4] Type checking...${RESET}"
	@uv run mypy src/ --ignore-missing-imports || true
	@echo "${YELLOW}⚠ Type check complete (warnings only)${RESET}"
	@echo "${CYAN}[4/4] Running tests...${RESET}"
	@uv run pytest tests/ -v --tb=short
	@echo ""
	@echo "${GREEN}══════════════════════════════════════${RESET}"
	@echo "${GREEN}  All CI checks passed! Safe to push.${RESET}"
	@echo "${GREEN}══════════════════════════════════════${RESET}"

fix: ## Auto-fix all lint and format issues
	uv run ruff check src/ tests/ --fix
	uv run ruff format src/ tests/
	@echo "${GREEN}✓ All files fixed${RESET}"

test: ## Run tests
	uv run pytest tests/

test-v: ## Run tests with verbose output
	uv run pytest tests/ -v

test-cov: ## Run tests with coverage
	uv run pytest tests/ --cov=src/app --cov-report=term-missing

##@ Services
up: ## Start postgres and redis (idempotent)
	@docker compose up -d postgres redis
	@echo "${GREEN}✓ Services started${RESET}"

down: ## Stop all services
	@docker compose down

ps: ## Show running services
	@docker compose ps

logs: ## Tail logs from all services
	@docker compose logs -f

wait-healthy: ## Wait for postgres and redis to be healthy
	@echo "Waiting for services to be healthy..."
	@until docker compose exec -T postgres pg_isready -U postgres > /dev/null 2>&1; do sleep 1; done
	@until docker compose exec -T redis redis-cli ping > /dev/null 2>&1; do sleep 1; done
	@echo "${GREEN}✓ All services healthy${RESET}"

##@ Database
migrate: ## Run database migrations
	@uv run alembic upgrade head
	@echo "${GREEN}✓ Migrations complete${RESET}"

migrate-new: ## Create new migration (usage: make migrate-new msg="add users table")
	@if [ -z "$(msg)" ]; then \
		echo "${YELLOW}Usage: make migrate-new msg=\"your migration message\"${RESET}"; \
		exit 1; \
	fi
	@uv run alembic revision --autogenerate -m "$(msg)"

migrate-down: ## Rollback last migration
	@uv run alembic downgrade -1

migrate-reset: ## Reset database (⚠️ deletes all data)
	@echo "${YELLOW}⚠ This will delete all data!${RESET}"
	@read -p "Are you sure? [y/N] " confirm && [ "$$confirm" = "y" ] || exit 1
	@docker compose exec -T postgres psql -U postgres -c "DROP DATABASE IF EXISTS nicks_api;"
	@docker compose exec -T postgres psql -U postgres -c "CREATE DATABASE nicks_api;"
	@docker compose exec -T postgres psql -U postgres -d nicks_api -c "CREATE EXTENSION IF NOT EXISTS vector;"
	@uv run alembic upgrade head
	@echo "${GREEN}✓ Database reset complete${RESET}"

db-shell: ## Open postgres shell
	@docker compose exec postgres psql -U postgres -d nicks_api

redis-cli: ## Open redis CLI
	@docker compose exec redis redis-cli

##@ Celery (individual processes)
worker: ## Run Celery worker
	uv run celery -A app.worker.celery_app worker --loglevel=info -Q default,generation,embedding,subagents

worker-dev: ## Run Celery worker with auto-reload
	uv run watchmedo auto-restart --directory=./src --pattern='*.py' --recursive -- \
		celery -A app.worker.celery_app worker --loglevel=info -Q default,generation,embedding

beat: ## Run Celery beat scheduler
	uv run celery -A app.worker.celery_app beat --loglevel=info

flower: ## Run Flower monitoring UI (port 5555)
	uv run celery -A app.worker.celery_app flower --port=5555

##@ Web Dashboard
web: _ensure-web-deps ## Install deps + run web dashboard
	@cd web && npm run dev

web-build: ## Build web dashboard for production
	@cd web && npm run build

web-preview: ## Preview production build
	@cd web && npm run preview

##@ Testing

seed-test: ## Seed test memories (30 items with varied ages) for E2E testing
	@uv run python scripts/seed_test_memories.py

##@ Cleanup
clean: ## Remove python cache files
	@find . -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null || true
	@find . -type f -name "*.pyc" -delete 2>/dev/null || true
	@find . -type d -name ".pytest_cache" -exec rm -rf {} + 2>/dev/null || true
	@find . -type d -name ".ruff_cache" -exec rm -rf {} + 2>/dev/null || true
	@find . -type d -name ".mypy_cache" -exec rm -rf {} + 2>/dev/null || true
	@echo "${GREEN}✓ Cache cleaned${RESET}"

nuke: ## ⚠️ Remove all docker volumes (DELETES ALL DATA)
	@echo "${YELLOW}⚠ This will delete ALL docker volumes including database!${RESET}"
	@read -p "Are you sure? [y/N] " confirm && [ "$$confirm" = "y" ] || exit 1
	@docker compose down -v
	@echo "${GREEN}✓ All volumes removed${RESET}"

##@ Internal (dependencies)
_ensure-env:
	@if [ ! -f .env ]; then \
		echo "${YELLOW}Creating .env from .env.example...${RESET}"; \
		cp .env.example .env; \
		echo "${GREEN}✓ .env created${RESET}"; \
	fi

_ensure-deps:
	@if [ ! -d .venv ] || [ pyproject.toml -nt uv.lock ]; then \
		echo "${YELLOW}Installing dependencies...${RESET}"; \
		uv sync --extra dev; \
		echo "${GREEN}✓ Dependencies installed${RESET}"; \
	fi

_ensure-web-deps:
	@if [ ! -d web/node_modules ]; then \
		echo "${YELLOW}Installing web dependencies...${RESET}"; \
		cd web && npm install; \
		echo "${GREEN}✓ Web dependencies installed${RESET}"; \
	fi
