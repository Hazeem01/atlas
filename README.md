# Atlas

AI-powered market intelligence and portfolio decision-support platform for US equities and ETFs.

Atlas is a **modular monolith**: one Python package (`backend/atlas`) shared by the API and worker processes, plus a Next.js web app (`apps/web`). PostgreSQL is the system of record. Redis and microservices are not part of v0.1.

v0.1 is a **research foundation** (manually maintained portfolio + sourced research). It does not emit recommendations or predictions.

## Repository layout

```
apps/web          Next.js App Router (TypeScript)
backend/          FastAPI + worker Python package
  atlas/          Application code (modules, api, calculation, …)
  alembic/        Database migrations
  tests/          Backend unit/integration tests
docs/             PRD, architecture, engineering plans
infrastructure/   Deploy/compose helpers
tests/e2e         Optional repo-level e2e harness
```

Empty `services/*` directories from the initial scaffold were removed (System Architecture conflict C-01). Domain capabilities live under `backend/atlas/modules/` and `backend/atlas/calculation/`, not as separate deployables.

## Prerequisites

- Python 3.12+
- Node.js 20+
- Docker (for local PostgreSQL)

## Local setup

```bash
# 1. Environment template (no secrets committed)
cp .env.example .env
# Defaults match docker-compose Postgres (host port 5433):
# DATABASE_URL=postgresql+psycopg://atlas:atlas@localhost:5433/atlas

# 2. Start PostgreSQL and wait until ready
make db-up
make db-ready

# 3. Backend
make install
make migrate          # Alembic upgrade head (Stage 1 baseline + Stage 2 Research Foundation schema)
make api              # http://localhost:8000 — health + /api/v1/auth/*
# Worker entrypoint (stub until later stages):
cd backend && python -m atlas.worker

# 4. Web shell (auth forms: /register, /login)
make install-web
cd apps/web && npm run dev   # http://localhost:3000
```

### Auth (Stage 3)

D9 (identity provider) remains open. v0.1 uses the Tech Spec deferred fallback:
email/password with Argon2id hashes and server-side sessions in an httpOnly cookie.

```bash
# Register (sets atlas_session cookie)
curl -s -c - -X POST http://localhost:8000/api/v1/auth/register \
  -H 'Content-Type: application/json' \
  -d '{"email":"you@example.com","password":"correct-horse-1"}'

# Login, me, logout — see Tech Spec §14.2 /auth
```

Set `SESSION_SECRET` for staging/production. Local/test use a non-production fallback.

### Instruments + market data (Stage 4)

Seed the development fixture universe (D4 open — not a production universe decision):

```bash
make seed-instruments
```

Authenticated APIs (session cookie required):

- `GET /api/v1/instruments?query=`
- `GET /api/v1/instruments/{id_or_symbol}`
- `GET /api/v1/market-data/quotes/{id_or_symbol}`
- `GET /api/v1/market-data/history/{id_or_symbol}?from=&to=`

Web UI: `/instruments` (search) and `/instruments/[symbol]` (detail + quote freshness).

Market data uses `MARKET_DATA_PROVIDER=fake` (`fixture-dev`). **Not production market data.** D3/D4/D18 remain open — see `docs/engineering/STAGE-4-MARKET-DATA.md`.

### Alembic workflow

```bash
make migrate                         # apply migrations
make migrate-gen MSG="add users"     # autogenerate (Stage 2+)
cd backend && python -m alembic current
cd backend && python -m alembic history
```

Stage 1 ships an empty baseline revision. Stage 2 adds the Research Foundation schema (Tech Spec §6): users, sessions, instruments, portfolios, holdings, watchlists, market data, evidence, research artifacts, notes, and jobs.

Intentionally absent (later stages / excluded from v0.1): predictions, decisions, market_context, orders, fills, broker accounts, alerts, cash ledger, tax lots.

### Health checks

```bash
curl -s http://localhost:8000/health
curl -s http://localhost:8000/ready
```

`/ready` reports database up/down without exposing connection strings or credentials.

## Validation

```bash
make skeleton-check
# or: make lint typecheck test web-lint web-typecheck compose-config
```

## Configuration

See `.env.example` for variable names (Tech Spec §21). Never commit `.env` or real credentials (`AGENTS.md`).

Web ↔ API base URL: `ATLAS_API_BASE_URL` / `NEXT_PUBLIC_ATLAS_API_BASE_URL` (see `apps/web/lib/api/` and `apps/web/README.md`).

## Documentation

- Product: `docs/product/PRD-v0.1.md`
- Architecture: `docs/architecture/TECHNICAL-SPECIFICATION-v0.1.md`
- Implementation stages: `docs/engineering/IMPLEMENTATION-PLAN-v0.1.md`
- Stage 4 market-data port / fixture: `docs/engineering/STAGE-4-MARKET-DATA.md`
- Engineering rules: `AGENTS.md`
