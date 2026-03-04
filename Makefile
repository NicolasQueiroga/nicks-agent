# Nick's API - Makefile
# Run `make help` to see all available commands

.PHONY: help install up down up-all logs logs-postgres logs-redis \
        run dev migrate migrate-new migrate-reset db-shell redis-cli \
        test test-v lint format check clean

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

##@ Setup
install: ## Install dependencies with uv
	uv sync

init: up wait-healthy migrate ## First-time setup: start services and run migrations
	@echo ""
	@echo "${GREEN}✓ Setup complete!${RESET}"
	@echo ""
	@echo "Next steps:"
	@echo "  1. Copy .env.example to .env and configure"
	@echo "  2. Run: make run"

##@ Services (Docker)
up: ## Start postgres and redis (background)
	docker compose up -d postgres redis
	@echo "${GREEN}✓ Services starting...${RESET}"
	@echo "  Run 'make logs' to see logs"
	@echo "  Run 'make wait-healthy' to wait for services"

down: ## Stop all services
	docker compose down

up-all: ## Start all services including API in docker
	docker compose --profile api up -d

logs: ## Show logs from all services
	docker compose logs -f

logs-postgres: ## Show postgres logs
	docker compose logs -f postgres

logs-redis: ## Show redis logs
	docker compose logs -f redis

ps: ## Show running services
	docker compose ps

wait-healthy: ## Wait for postgres and redis to be healthy
	@echo "Waiting for postgres..."
	@until docker compose exec -T postgres pg_isready -U postgres > /dev/null 2>&1; do \
		sleep 1; \
	done
	@echo "${GREEN}✓ Postgres ready${RESET}"
	@echo "Waiting for redis..."
	@until docker compose exec -T redis redis-cli ping > /dev/null 2>&1; do \
		sleep 1; \
	done
	@echo "${GREEN}✓ Redis ready${RESET}"

##@ Development
run: ## Run FastAPI server (reload mode)
	uv run uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

dev: up wait-healthy migrate run ## Start services, run migrations, and start server

##@ Celery
worker: ## Run Celery worker
	uv run celery -A app.worker.celery_app worker --loglevel=info -Q default,generation

worker-dev: ## Run Celery worker with auto-reload (dev mode)
	uv run watchmedo auto-restart --directory=./src --pattern='*.py' --recursive -- \
		celery -A app.worker.celery_app worker --loglevel=info -Q default,generation

beat: ## Run Celery beat scheduler (for periodic tasks)
	uv run celery -A app.worker.celery_app beat --loglevel=info

flower: ## Run Flower monitoring UI (port 5555)
	uv run celery -A app.worker.celery_app flower --port=5555

##@ Web Dashboard
web-install: ## Install web dashboard dependencies
	cd web && npm install

web: ## Run web dashboard dev server (port 3000)
	cd web && npm run dev

web-build: ## Build web dashboard for production
	cd web && npm run build

web-preview: ## Preview production build
	cd web && npm run preview

##@ Database
migrate: ## Run database migrations
	uv run alembic upgrade head
	@echo "${GREEN}✓ Migrations complete${RESET}"

migrate-new: ## Create new migration (usage: make migrate-new msg="add users table")
	@if [ -z "$(msg)" ]; then \
		echo "${YELLOW}Usage: make migrate-new msg=\"your migration message\"${RESET}"; \
		exit 1; \
	fi
	uv run alembic revision --autogenerate -m "$(msg)"

migrate-down: ## Rollback last migration
	uv run alembic downgrade -1

migrate-reset: ## Reset database (drop all, recreate)
	@echo "${YELLOW}⚠ This will delete all data!${RESET}"
	@read -p "Are you sure? [y/N] " confirm && [ "$$confirm" = "y" ] || exit 1
	docker compose exec -T postgres psql -U postgres -c "DROP DATABASE IF EXISTS nicks_api;"
	docker compose exec -T postgres psql -U postgres -c "CREATE DATABASE nicks_api;"
	docker compose exec -T postgres psql -U postgres -d nicks_api -c "CREATE EXTENSION IF NOT EXISTS vector;"
	uv run alembic upgrade head
	@echo "${GREEN}✓ Database reset complete${RESET}"

db-shell: ## Open postgres shell
	docker compose exec postgres psql -U postgres -d nicks_api

redis-cli: ## Open redis CLI
	docker compose exec redis redis-cli

##@ Testing
test: ## Run tests
	uv run pytest tests/ --ignore=tests/services/test_llm_providers.py

test-v: ## Run tests with verbose output
	uv run pytest tests/ -v --ignore=tests/services/test_llm_providers.py

test-cov: ## Run tests with coverage
	uv run pytest tests/ --cov=src/app --cov-report=term-missing --ignore=tests/services/test_llm_providers.py

##@ Code Quality
lint: ## Run linter (ruff check)
	uv run ruff check src/ tests/

format: ## Format code (ruff format + fix)
	uv run ruff check src/ tests/ --fix
	uv run ruff format src/ tests/

format-check: ## Check formatting without changes
	uv run ruff format --check src/ tests/

typecheck: ## Run type checker (mypy) - warnings only for now
	uv run mypy src/ --ignore-missing-imports || true

security: ## Run security checks (bandit)
	uv run bandit -r src/ -c pyproject.toml

deadcode: ## Find dead code (vulture)
	uv run vulture src/ --min-confidence 80

quality: lint format-check typecheck ## Run all quality checks (no tests)

check: quality test ## Run all checks including tests

ci: ## Run all CI checks locally before pushing
	@echo "${CYAN}Running CI checks locally...${RESET}"
	@echo ""
	@echo "${YELLOW}[1/5] Checking lock file...${RESET}"
	uv lock --dry-run
	@echo "${GREEN}✓ Lock file OK${RESET}"
	@echo ""
	@echo "${YELLOW}[2/5] Checking formatting...${RESET}"
	uv run ruff format --check src/ tests/
	@echo "${GREEN}✓ Formatting OK${RESET}"
	@echo ""
	@echo "${YELLOW}[3/5] Linting...${RESET}"
	uv run ruff check src/ tests/
	@echo "${GREEN}✓ Lint OK${RESET}"
	@echo ""
	@echo "${YELLOW}[4/5] Type checking...${RESET}"
	uv run mypy src/ --ignore-missing-imports || true
	@echo "${YELLOW}⚠ Type check complete (warnings only)${RESET}"
	@echo ""
	@echo "${YELLOW}[5/5] Running tests...${RESET}"
	uv run pytest tests/ --ignore=tests/services/test_llm_providers.py -v --tb=short
	@echo "${GREEN}✓ Tests OK${RESET}"
	@echo ""
	@echo "${GREEN}══════════════════════════════════════${RESET}"
	@echo "${GREEN}  All CI checks passed! Safe to push.${RESET}"
	@echo "${GREEN}══════════════════════════════════════${RESET}"

##@ Cleanup
clean: ## Remove python cache files
	find . -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null || true
	find . -type f -name "*.pyc" -delete 2>/dev/null || true
	find . -type d -name ".pytest_cache" -exec rm -rf {} + 2>/dev/null || true
	find . -type d -name ".ruff_cache" -exec rm -rf {} + 2>/dev/null || true
	@echo "${GREEN}✓ Cache cleaned${RESET}"

clean-all: clean down ## Clean cache and stop services
	@echo "${GREEN}✓ All cleaned${RESET}"

nuke: ## ⚠️  Remove all docker volumes (DELETES ALL DATA)
	@echo "${YELLOW}⚠ This will delete ALL docker volumes including database!${RESET}"
	@read -p "Are you sure? [y/N] " confirm && [ "$$confirm" = "y" ] || exit 1
	docker compose down -v
	@echo "${GREEN}✓ All volumes removed${RESET}"
