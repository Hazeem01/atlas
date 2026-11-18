# Atlas local development helpers.
# See README.md for full bootstrap instructions.

.PHONY: help install install-web db-up db-down db-ready migrate migrate-gen \
	alembic-current alembic-heads seed-instruments api worker lint typecheck test \
	web-lint web-typecheck web-test web-build skeleton-check compose-config

BACKEND_DIR := backend
WEB_DIR := apps/web

help:
	@echo "Atlas development targets:"
	@echo "  make install          Install Python package + dev tooling"
	@echo "  make install-web      Install Next.js dependencies"
	@echo "  make db-up            Start PostgreSQL via Docker Compose"
	@echo "  make db-down          Stop PostgreSQL"
	@echo "  make db-ready         Wait until Postgres accepts connections"
	@echo "  make migrate          Apply Alembic migrations (alembic upgrade head)"
	@echo "  make migrate-gen MSG='...'  Generate a new Alembic revision"
	@echo "  make alembic-current  Show current Alembic revision"
	@echo "  make alembic-heads    Show Alembic head revision(s)"
	@echo "  make api              Run FastAPI (uvicorn) on :8000"
	@echo "  make worker           Run research job worker (poll loop)"
	@echo "  make lint             Ruff check (backend)"
	@echo "  make typecheck        mypy (backend)"
	@echo "  make test             pytest (backend)"
	@echo "  make web-lint         ESLint (web)"
	@echo "  make web-typecheck    tsc --noEmit (web)"
	@echo "  make web-test         Node unit tests (web display helpers)"
	@echo "  make web-build        Next.js production build"
	@echo "  make compose-config   Validate docker-compose.yml"
	@echo "  make seed-instruments Seed Stage 4 fixture instruments (dev/test)"
	@echo "  make skeleton-check   Run backend+web validation suite"

install:
	cd $(BACKEND_DIR) && python3 -m pip install -e ".[dev]"

install-web:
	cd $(WEB_DIR) && npm install

db-up:
	docker compose up -d postgres

db-down:
	docker compose down

db-ready:
	@echo "Waiting for PostgreSQL..."
	@for i in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 16 17 18 19 20; do \
		docker compose exec -T postgres pg_isready -U atlas -d atlas >/dev/null 2>&1 && exit 0; \
		sleep 1; \
	done; \
	echo "PostgreSQL did not become ready in time"; exit 1

migrate:
	cd $(BACKEND_DIR) && python3 -m alembic upgrade head

migrate-gen:
	@test -n "$(MSG)" || (echo 'Usage: make migrate-gen MSG="description"' && exit 1)
	cd $(BACKEND_DIR) && python3 -m alembic revision --autogenerate -m "$(MSG)"

alembic-current:
	cd $(BACKEND_DIR) && python3 -m alembic current

alembic-heads:
	cd $(BACKEND_DIR) && python3 -m alembic heads

seed-instruments:
	cd $(BACKEND_DIR) && python3 -m atlas.scripts.seed_instruments

api:
	cd $(BACKEND_DIR) && python3 -m uvicorn atlas.main:app --reload --port 8000

worker:
	cd $(BACKEND_DIR) && python3 -m atlas.worker

lint:
	cd $(BACKEND_DIR) && python3 -m ruff check atlas tests
	cd $(BACKEND_DIR) && python3 -m ruff format --check atlas tests

typecheck:
	cd $(BACKEND_DIR) && python3 -m mypy atlas

test:
	cd $(BACKEND_DIR) && python3 -m pytest

web-lint:
	cd $(WEB_DIR) && npm run lint

web-typecheck:
	cd $(WEB_DIR) && npm run typecheck

web-test:
	cd $(WEB_DIR) && npm run test:unit

web-build:
	cd $(WEB_DIR) && npm run build

compose-config:
	docker compose config >/dev/null
	@echo "docker-compose.yml is valid."

skeleton-check: lint typecheck test web-lint web-typecheck web-test compose-config
	@echo "Backend and web validation checks passed."
