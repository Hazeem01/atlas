# Atlas Technical Specification v0.1

**Status:** Draft for engineering. Product requirements remain governed by `docs/product/PRD-v0.1.md`. Architecture intent remains governed by `docs/decisions/ADR-001-initial-architecture.md`.  
**Date:** 2026-08-27  
**Author:** Atlas Tech Lead (AI assistant; not an autonomous product owner)  
**Scope:** Concrete technical design for the Atlas v0.1 Research Foundation. **No application code in this document.**  
**Related:** `AGENTS.md`, `docs/product/PRD-v0.1.md`, `docs/product/PRODUCT-MANAGER-BRIEF.md`, `docs/architecture/SYSTEM-ARCHITECTURE-v0.1.md`, `docs/decisions/ADR-001-initial-architecture.md`, `docs/engineering/IMPLEMENTATION-PLAN-v0.1.md`

**Authority order:** PRD Product-Owner Decisions (POD-*) and ADR-001 override this document where they conflict. Unresolved PRD §7 items (D3–D18) must not be invented here; where a technical fallback is required to keep design unblocked, it is labelled **Deferred fallback** and remains subject to product-owner override.

**Relationship to System Architecture v0.1:** That document is **Proposed / Not approved**. This specification is the engineering contract for implementation planning. Where it narrows or simplifies the proposed System Architecture (for example: fewer v0.1 domain modules; `notes` as its own module; no user-facing Market Context / Prediction / Decision), it does so to match the PRD MVP and the Tech Lead brief. It does **not** rewrite or remove the System Architecture document.

**This document does not authorise:** recommendations, predictions, trading, broker integration, options, crypto, alerts, Market Context UI, or LLM participation in portfolio maths.

---

## 0. Executive summary

Atlas v0.1 is a **modular monolith**:

| Runtime | Technology | Role |
| --- | --- | --- |
| Web | Next.js (App Router) + TypeScript | Presentation only; no financial maths; no vendor secrets |
| API | Python + FastAPI | HTTP boundary, authn/authz, orchestration |
| Worker | Same Python package, separate entrypoint | Ingestion, research jobs, background work |
| Database | PostgreSQL | System of record |
| Object storage (optional in earliest stages) | S3-compatible | Immutable raw vendor payloads and large AI artifacts |

v0.1 domain modules (implemented): **identity**, **instruments**, **market_data**, **portfolio**, **watchlist**, **research**, **evidence**, **notes**.

Reserved extension points (boundaries only; no tables, endpoints, or UI): **market_context**, **predictions**, **decisions**, **paper_trading**, **broker**.

Deterministic portfolio maths live in an isolated **calculation kernel** with **no LLM dependency**. Evidence is a first-class persisted entity. Research is sourced summarisation only.

---

## 1. Technical architecture

### 1.1 Style

- **Modular monolith** (ADR-001). One deployable Python application package shared by API and worker.
- **Thin web client** as a separate build artifact.
- **No microservices** in v0.1. Empty `services/ml`, `services/quant`, `services/research` directories in the current tree are **not** separate deployables; Stage 0 of the implementation plan consolidates them into the monolith package layout (see §2 and conflict C-01 in System Architecture).

### 1.2 Runtime containers (v0.1)

```
Browser
   │ HTTPS
   ▼
Next.js (apps/web)  ──JSON/session──▶  FastAPI (API process)
                                            │
                                            ├── PostgreSQL
                                            │
                                            └── enqueues jobs (same DB)
                                                   │
                                                   ▼
                                            Worker process (same package)
                                                   ├── Market-data adapters
                                                   └── LLM adapter
```

Redis is **not** required in v0.1. ADR-001 permits Redis; this specification narrows to Postgres-backed queue + in-process/read-model caching until a measured need appears (shared cache across API replicas, distributed rate limits, or queue pressure).

### 1.3 Layering inside the Python package

| Layer | Responsibility | Must not |
| --- | --- | --- |
| Interface (HTTP) | Routes, request/response schemas, auth middleware, rate limits, error mapping | Own business rules or SQL |
| Application | Use cases / journeys (J1–J9), transactions, orchestration | Call vendor SDKs directly |
| Domain modules | Invariants, entities, repository interfaces | Depend on FastAPI, Next.js, or vendor SDKs |
| Calculation kernel | Pure deterministic maths | I/O, clock, LLM, network |
| Ports | Interfaces for market data, LLM, auth provider, object store, clock, job queue | Contain domain rules |
| Adapters / infrastructure | Postgres, vendor clients, LLM client, migrations, config | Be imported by domain internals |

**Dependency rule:** domain and calculation kernel must not import adapters. Vendor replacement must not rewrite portfolio or research domain code.

### 1.4 Principles carried forward

- Evidence-driven, testable, explainable, risk-aware (`AGENTS.md`, PRD).
- Never claim certainty about future markets.
- Preserve raw financial payloads where ingested.
- No look-ahead in displayed as-of data.
- User ownership enforced server-side.

---

## 2. Repository structure

### 2.1 Target layout (v0.1)

The empty scaffold today is microservice-shaped. The target layout for implementation is:

```
atlas/
├── AGENTS.md
├── README.md
├── apps/
│   └── web/                      # Next.js App Router (TypeScript)
├── backend/                      # Single Python application package
│   ├── pyproject.toml
│   ├── alembic/
│   ├── atlas/
│   │   ├── main.py               # FastAPI app factory
│   │   ├── worker.py             # Worker entrypoint
│   │   ├── config/
│   │   ├── shared/               # Money, horizon, ids, errors (no I/O)
│   │   ├── calculation/          # Deterministic kernel (no I/O, no LLM)
│   │   ├── modules/
│   │   │   ├── identity/
│   │   │   ├── instruments/
│   │   │   ├── market_data/
│   │   │   ├── portfolio/
│   │   │   ├── watchlist/
│   │   │   ├── research/
│   │   │   ├── evidence/
│   │   │   └── notes/
│   │   ├── application/          # Use-case orchestration
│   │   ├── api/                  # HTTP routers + schemas
│   │   └── infrastructure/       # Adapters: db, vendors, llm, queue, auth
│   └── tests/
├── docs/
├── infrastructure/               # Railway / Docker compose helpers
├── data/                         # Local raw/processed fixtures (gitignored payloads)
└── tests/                        # Optional repo-level e2e harness
```

### 2.2 What happens to existing empty directories

| Current path | v0.1 disposition |
| --- | --- |
| `apps/web` | Keep; becomes Next.js app |
| `services/api`, `services/worker` | Fold into `backend/atlas` entrypoints; do not deploy as separate products |
| `services/ml`, `services/quant`, `services/research` | Do **not** become microservices. Quant maths → `calculation/`; research domain → `modules/research`; ML reserved for later (no code) |
| `packages/*` | Optional shared TS types for web only; no parallel Python packages required |

### 2.3 Module package shape (Python)

Each domain module under `atlas/modules/<name>/` exposes:

```
<name>/
  domain/          # entities, value objects, invariants
  application/     # module-local use cases (optional; may live in atlas/application)
  ports.py         # repository / service interfaces
  infrastructure/  # SQL repositories implementing ports (may live under atlas/infrastructure)
```

Cross-module imports are allowed only against published ports/types, never against another module’s SQL tables.

---

## 3. Backend architecture

### 3.1 Stack

| Concern | Choice |
| --- | --- |
| Language | Python 3.12+ |
| API framework | FastAPI |
| Validation | Pydantic v2 at HTTP boundary |
| DB access | SQLAlchemy (prefer explicit Core/SQL for financial reads) |
| Migrations | Alembic (required) |
| Typing | mypy on domain + calculation |
| Lint | Ruff |

### 3.2 Process model

- **API process:** handles authenticated HTTP; runs calculation kernel inline for portfolio snapshot (≤50 holdings, NFR-10).
- **Worker process:** market-data ingest, research pipeline, retries. Shares code and DB with API.
- **Scheduler:** platform cron (Railway) that enqueues jobs; holds no domain logic.

### 3.3 Transaction policy

- One DB transaction per use case write.
- Job enqueue for follow-up work happens in the **same** transaction as the domain write when using a Postgres-backed queue (transactional outbox semantics).
- Long-running vendor/LLM work never blocks an HTTP request that must stay interactive; research generation is asynchronous (explicit pending state).

### 3.4 Numeric policy

- Money and quantity: `Decimal` / Postgres `NUMERIC`.
- Display weights may round for UI; canonical weight maths use exact Decimal until display formatting.
- Currency stored explicitly even though v0.1 is USD-only (POD-2).

---

## 4. Frontend architecture

### 4.1 Stack

| Concern | Choice |
| --- | --- |
| Framework | Next.js (App Router) |
| Language | TypeScript (strict) |
| Rendering | Server Components by default; Client Components only where interactivity requires (charts, forms) |

### 4.2 Explicit server/client boundary

| Runs on server | Runs on client |
| --- | --- |
| Session-aware page shells, disclaimer framing | Chart interactions |
| Fetching portfolio/research via BFF or direct API with cookies | Local form state before submit |
| Auth-gated redirects | Optimistic UI only if server remains source of truth |

**Hard rules:**

1. No portfolio maths in the browser (FR-15, AC-16, NFR-16).
2. No market-data or LLM API keys in client bundles (NFR-4).
3. Framing (not advice / no certainty) must be visible in the authenticated shell (AC-3).
4. Frontend may display as-of timestamps and typed unavailable states; it must not invent quotes or company profiles.

### 4.3 Route map (product surfaces, not Market Context)

Illustrative App Router routes:

- `/` — authenticated home (watchlist + portfolio entry)
- `/login`, `/logout` — auth flows (shape depends on D9)
- `/instruments/[symbol]` — profile, quote, chart, research lenses, notes
- `/portfolio` — holdings CRUD + snapshot
- `/watchlist` — watchlist CRUD

No routes for predictions, decisions, market context dashboard, paper trading, or broker connect (AC-23).

---

## 5. Domain / module boundaries

### 5.1 Implemented modules (v0.1)

| Module | Owns | Must not own |
| --- | --- | --- |
| **identity** | User account, credential/subject reference, session, tenancy anchor | Portfolio, research content |
| **instruments** | Canonical instrument id, extensible instrument type, symbol, name, venue/exchange metadata, universe membership flags, thin profile fields needed for F-03 | Prices, portfolio maths |
| **market_data** | Quotes, price history, freshness metadata, vendor payload references, ingest runs | Research prose, portfolio weights |
| **portfolio** | One portfolio per user, holdings, optional average cost, optional acquired date | Prices, recommendations |
| **watchlist** | Per-user watchlist membership | Prices |
| **research** | Research requests/artifacts, horizon lenses, prompt/model version refs, pipeline status | Numbers of its own; Predictions; Decisions |
| **evidence** | Evidence records and links from research artifacts | Interpretation outcomes; user notes |
| **notes** | Private user notes on instruments | Auto-conversion to Decisions |

### 5.2 Allowed dependency directions (v0.1)

```
research ──▶ evidence, instruments, market_data
notes ──────▶ identity, instruments
watchlist ──▶ identity, instruments
portfolio ──▶ identity, instruments
market_data ▶ instruments
evidence ───▶ instruments (optional FK)
calculation ◀── used by application layer with portfolio + market_data read models
```

**Invariant:** `portfolio` domain does not call market-data vendors. Valuation is an application-layer join of portfolio holdings + market_data quotes through the calculation kernel, so the book still loads when quotes are missing (NFR-9).

**Invariant:** nothing deterministic depends on `research` prose. Later stages cite **Evidence**, not chat text.

### 5.3 Reserved extension points (not implemented)

| Extension | Joint provided now | Forbidden in v0.1 |
| --- | --- | --- |
| **market_context** | Evidence can later cite a context id; horizon vocabulary shared | UI, tables, endpoints |
| **predictions** | Evidence ids, horizon enum, model/prompt version fields on artifacts | Emission, UI, tables |
| **decisions** | Evidence citation model; portfolio id exists | Emission, UI, tables |
| **options / crypto** | Extensible `instrument_type` (not a closed two-value enum) | User-facing classes, holdings, research surfaces |
| **paper_trading** | Instrument + portfolio identities reusable | Orders, fills, ledgers |
| **broker** | Separate future security domain | Credentials, connect UX |

Thin concentration (F-08) is computed in the calculation/application layer from weights; it is **not** a separate `risk` microservice or v0.1 module with its own schema.

Issuer/ETF descriptive fields required for long-lens structured content live as **instrument profile attributes** (and/or market_data structured facts) in v0.1. A separate `fundamentals` deployable is not introduced. A future fundamentals module remains compatible if split later.

---

## 6. PostgreSQL data model

### 6.1 Conventions

| Rule | Specification |
| --- | --- |
| Primary keys | UUID (`uuid`), generated in application or DB (`gen_random_uuid()`) |
| Timestamps | `timestamptz`, stored and computed in **UTC** |
| Money / quantity | `NUMERIC` (suggested scale: quantity 8 dp; money 6–8 dp internal) |
| Currency | Explicit `CHAR(3)` / `TEXT` check `USD` in v0.1 |
| Ownership | `user_id` FK on all user-owned rows; server-side checks required |
| Migrations | Alembic only; no hand-edit production schema |
| Soft deletes | Optional; if used, queries must filter consistently. Prefer hard delete for notes/watchlist items; retain Evidence per D10 policy |

### 6.2 Logical schemas

Recommended Postgres schemas matching modules (single database):

`identity`, `instruments`, `market_data`, `portfolio`, `watchlist`, `research`, `evidence`, `notes`, plus `jobs` (queue) and optional `audit`.

Tables below are the **minimum** relational model. Column lists are engineering contracts for migrations; product-open items are marked.

### 6.3 Tables created in v0.1

#### `identity.users`

| Column | Type | Notes |
| --- | --- | --- |
| id | UUID PK | |
| email | CITEXT/TEXT UNIQUE | |
| auth_subject | TEXT NULL | External IdP subject when D9 chooses hosted IdP |
| password_hash | TEXT NULL | Only if D9 chooses password; never plaintext |
| created_at | timestamptz | UTC |
| updated_at | timestamptz | UTC |
| last_login_at | timestamptz NULL | |

#### `identity.sessions` (if first-party sessions)

| Column | Type | Notes |
| --- | --- | --- |
| id | UUID PK | |
| user_id | UUID FK → users | ON DELETE CASCADE |
| token_hash | TEXT UNIQUE | Store hash only |
| expires_at | timestamptz | |
| created_at | timestamptz | |
| revoked_at | timestamptz NULL | |

Exact session vs JWT vs magic-link token tables depend on **D9**. The boundary is: Atlas owns an internal `user_id`; external auth is behind a port.

#### `instruments.instruments`

| Column | Type | Notes |
| --- | --- | --- |
| id | UUID PK | Surrogate; never vendor id as PK |
| symbol | TEXT | Uppercase ticker for US listings |
| name | TEXT | |
| instrument_type | TEXT | Extensible; v0.1 enabled values `EQUITY`, `ETF` |
| exchange | TEXT NULL | |
| currency | CHAR(3) | Default `USD` |
| is_active | BOOLEAN | Searchable when true |
| profile_json | JSONB NULL | Thin issuer/ETF descriptive fields |
| created_at | timestamptz | |
| updated_at | timestamptz | |

Indexes: unique `(symbol)` within active US universe for v0.1 (or unique `(symbol, exchange)` if D18 requires). Check constraint or application allow-list: v0.1 writes only `EQUITY`/`ETF`.

#### `portfolio.portfolios`

| Column | Type | Notes |
| --- | --- | --- |
| id | UUID PK | |
| user_id | UUID FK UNIQUE | **One portfolio per user** (POD-3) |
| base_currency | CHAR(3) | `USD` |
| created_at | timestamptz | |
| updated_at | timestamptz | |

#### `portfolio.holdings`

| Column | Type | Notes |
| --- | --- | --- |
| id | UUID PK | |
| portfolio_id | UUID FK → portfolios | |
| instrument_id | UUID FK → instruments | |
| quantity | NUMERIC | Must be > 0 |
| average_cost | NUMERIC NULL | Optional per-share USD (D6 fallback) |
| acquired_on | DATE NULL | Optional |
| created_at | timestamptz | |
| updated_at | timestamptz | |

Unique `(portfolio_id, instrument_id)`. No short quantities in v0.1 (application rule).

#### `watchlist.watchlist_items`

| Column | Type | Notes |
| --- | --- | --- |
| id | UUID PK | |
| user_id | UUID FK | |
| instrument_id | UUID FK | |
| created_at | timestamptz | |

Unique `(user_id, instrument_id)`.

#### `market_data.market_quotes`

| Column | Type | Notes |
| --- | --- | --- |
| id | UUID PK | |
| instrument_id | UUID FK | |
| price | NUMERIC | |
| currency | CHAR(3) | `USD` |
| as_of | timestamptz | When the price was true |
| observed_at | timestamptz | When Atlas learned it |
| source | TEXT | Vendor / feed id |
| is_delayed | BOOLEAN | |
| created_at | timestamptz | |

Index: `(instrument_id, as_of DESC)`. Prefer append-friendly design; “latest quote” is a query, not an overwrite requirement.

#### `market_data.market_price_history`

| Column | Type | Notes |
| --- | --- | --- |
| id | UUID PK | |
| instrument_id | UUID FK | |
| session_date | DATE | Exchange session date |
| open | NUMERIC NULL | |
| high | NUMERIC NULL | |
| low | NUMERIC NULL | |
| close | NUMERIC | |
| volume | NUMERIC NULL | |
| adjustment_policy | TEXT | e.g. `SPLIT_ADJUSTED` / `UNADJUSTED` — must be labelled in UI (FR-10) |
| observed_at | timestamptz | |
| source | TEXT | |
| created_at | timestamptz | |

Unique `(instrument_id, session_date, adjustment_policy, source)` (or equivalent). Index for chart range queries.

#### `evidence.evidence`

| Column | Type | Notes |
| --- | --- | --- |
| id | UUID PK | |
| source | TEXT | Human-readable source name |
| source_type | TEXT | e.g. `VENDOR_QUOTE`, `VENDOR_FUNDAMENTAL`, `FILING`, `NEWS`, `STRUCTURED_FIELD` |
| source_url | TEXT NULL | Or other locator |
| source_published_at | timestamptz NULL | As-of / published when available |
| captured_at | timestamptz | When Atlas captured it |
| instrument_id | UUID NULL FK | |
| horizon | TEXT NULL | `SHORT` / `MEDIUM` / `LONG` (POD-4) |
| claim_excerpt | TEXT | Claim or excerpt |
| generated_artifact_id | UUID NULL | Set when created for an artifact |
| model_version | TEXT NULL | Model id if AI-assisted extraction |
| prompt_version | TEXT NULL | |
| integrity_hash | TEXT NULL | Optional hash of excerpt+locator |
| created_at | timestamptz | |

#### `research.research_artifacts`

| Column | Type | Notes |
| --- | --- | --- |
| id | UUID PK | |
| instrument_id | UUID FK | |
| horizon | TEXT | `SHORT` / `MEDIUM` / `LONG` |
| status | TEXT | `PENDING` / `READY` / `REJECTED` / `FAILED` |
| body | TEXT NULL | Validated interpretive text only when READY |
| model_version | TEXT NULL | |
| prompt_version | TEXT NULL | |
| input_digest | TEXT NULL | Hash of supplied context bundle |
| validation_errors | JSONB NULL | Reasons if rejected |
| generated_at | timestamptz NULL | |
| created_at | timestamptz | |
| updated_at | timestamptz | |
| user_id | UUID NULL | If per-user generation; may be null if shared instrument research |

#### `research.research_artifact_evidence`

| Column | Type | Notes |
| --- | --- | --- |
| research_artifact_id | UUID FK | |
| evidence_id | UUID FK | |
| PRIMARY KEY | (research_artifact_id, evidence_id) | |

**Rule:** an artifact with `status=READY` must have ≥1 Evidence row linked. Empty sources ⇒ not shown as sourced research (FR-25, AC-21).

#### `notes.notes`

| Column | Type | Notes |
| --- | --- | --- |
| id | UUID PK | |
| user_id | UUID FK | |
| instrument_id | UUID FK | |
| body | TEXT | |
| created_at | timestamptz | |
| updated_at | timestamptz | |

### 6.4 Tables intentionally NOT created in v0.1

| Not created | Reason |
| --- | --- |
| predictions / prediction_* | POD-5, POD-9 |
| decisions / decision_* | POD-5, POD-9 |
| market_context / context_snapshots | POD-7 |
| orders | No paper/live trading |
| fills | No paper/live trading |
| broker_accounts / broker_credentials | Not committed; security domain later |
| alerts | D8 default out |
| cash_ledger / tax_lots | D5/D6 unresolved; optional average cost only |

---

## 7. Instrument model

### 7.1 Identity

- Surrogate UUID primary key.
- Display/search key: US ticker `symbol` (+ exchange when needed).
- Vendor identifiers are attributes on ingest metadata, never the sole PK (supports D3 vendor swap).

### 7.2 Extensible instrument type

`instrument_type` is a **string / open set**, not a closed DB enum limited to two values forever.

v0.1 **enabled** types:

- `EQUITY`
- `ETF`

Application validation rejects other types for create/search/hold/watch (AC-25). Future `OPTION`, `CRYPTO`, etc. require product PRD + migration of allow-list only — not a redesign of portfolio/Evidence FKs (POD-6, NFR-15, D18).

### 7.3 Universe behaviour

- Unsupported / out-of-universe symbols return typed `NOT_IN_UNIVERSE` / `NO_DATA` (FR-8, J9).
- Exact universe cutoff is **D4** (unresolved). Implementation uses a configurable membership source behind the instruments module.

---

## 8. Portfolio model

| Rule | Specification |
| --- | --- |
| Cardinality | Exactly one portfolio per user (UNIQUE `user_id`) |
| Side | Long-only; quantity > 0 |
| Currency | USD |
| Holding fields | instrument, quantity, optional average_cost, optional acquired_on |
| Cash | **Deferred fallback:** no cash row until D5 |
| Cost basis | **Deferred fallback:** optional average cost until D6; no tax lots |
| Corporate actions | Not auto-applied (FR-18); user updates quantity |

Portfolio never stores computed weights or P&L; those are derived at read time by the calculation kernel.

---

## 9. Evidence model

Evidence is a **first-class persisted entity** (POD-8). Provenance must not exist only inside an LLM transcript.

Minimum fields (see §6.3):

- id, source, source_type, source_url/reference, source_published_at, captured_at
- optional instrument_id, optional horizon
- claim/excerpt
- optional generated artifact reference, model/prompt version

**Creation rules:**

1. Only the research/evidence pipeline may mint Evidence used for sourced research.
2. Unsupported claims must not become Evidence (FR-25).
3. Research artifacts reference Evidence via `research_artifact_evidence`.
4. Future Prediction/Decision objects must be able to cite Evidence by id (joint only in v0.1).

---

## 10. Research model

### 10.1 Scope

v0.1 research is **sourced summarisation only** (F-10). Horizons use exact POD-4 definitions:

| Horizon code | Definition |
| --- | --- |
| SHORT | 1–20 trading days |
| MEDIUM | 1–6 months |
| LONG | 1+ years |

### 10.2 Pipeline

```
source
  → acquisition
  → normalisation
  → evidence extraction
  → research generation (LLM receives supplied/source-backed info only)
  → validation
  → persisted research artifact (+ Evidence links)
```

### 10.3 Validation gates (reject → do not show as sourced research)

- Missing sources / empty Evidence set
- Unqualified recommendation or prediction behaviour (buy/sell/hold directives, target prices, “will rise”, entry/exit prescriptions)
- Numeric claims not present in the supplied context bundle (invented numbers)
- Horizon mismatch / schema failure

Rejected artifacts are stored with `status=REJECTED` and reasons for audit; they are not presented as factual sourced research (AC-4, AC-21).

### 10.4 Async UX

Research generation is asynchronous. Instrument pages show structured data immediately and an explicit pending/error state per lens (addresses NFR-10 vs LLM latency).

---

## 11. Watchlist model

- One logical watchlist per user in v0.1 (items table keyed by `user_id`).
- Items reference supported instruments only.
- Persist add/remove across sessions (FR-12, AC-11).
- No prices owned by watchlist module; quotes joined at read time.

---

## 12. Notes model

- Private per-user notes attached to an instrument.
- Fields: body, timestamps; CRUD (FR-26, AC-22).
- Never auto-converted into Decision objects.
- **Deferred fallback for D17:** notes and cost basis are not sent to third-party LLMs by default.

---

## 13. Authentication / authorisation boundary

### 13.1 Authentication

- All portfolio, watchlist, notes, research history, and user Evidence access require authentication (FR-1–FR-3).
- Mechanism is **D9** (email/password vs magic link vs SSO). Behind an `AuthProvider` port.
- Atlas internal identity is always `user_id` (UUID).

**Deferred fallback if D9 deferred:** email + password with slow hash (Argon2id/bcrypt) and server-side sessions, private beta only — still subject to D9 override.

### 13.2 Authorisation

- Deny by default.
- Every user-owned read/write verifies `resource.user_id == authenticated_user_id` (or ownership via portfolio → user).
- Cross-tenant access returns 404 or 403 consistently (prefer 404 for existence hiding where appropriate).
- Reference data (instruments, public quotes) is readable to authenticated users; unauthenticated public access is out of scope for beta unless product expands.

### 13.3 Session boundary

- Sessions established only over HTTPS.
- Logout revokes server-side session (AC-2).
- CSRF protection for cookie-based mutating requests.

---

## 14. API architecture

### 14.1 General

- Style: REST + JSON over HTTPS.
- Prefix: `/api/v1`.
- Auth: session cookie or `Authorization` bearer depending on D9; documented per environment.
- Errors: problem+json-like envelope `{ "error": { "code", "message", "details?" } }`.
- Idempotency: safe GETs; POSTs that create research jobs use idempotency keys where practical.

### 14.2 Endpoint catalogue

#### `/auth`

| Method | Route | Auth | Purpose |
| --- | --- | --- | --- |
| POST | `/api/v1/auth/register` | No | Create account |
| POST | `/api/v1/auth/login` | No | Establish session |
| POST | `/api/v1/auth/logout` | Yes | Revoke session |
| GET | `/api/v1/auth/me` | Yes | Current user |

**Register request:** `{ "email": string, "password"?: string }` (password presence depends on D9).  
**Register response:** `{ "user": { "id", "email" } }` + Set-Cookie if session.  
**Validation:** email format; password policy if applicable.  
**Errors:** `409 EMAIL_TAKEN`, `400 VALIDATION`, `429 RATE_LIMITED`.

**Login request:** `{ "email", "password"? }` or magic-link consume token.  
**Errors:** `401 INVALID_CREDENTIALS`, `429 RATE_LIMITED`.

---

#### `/instruments`

| Method | Route | Auth | Purpose |
| --- | --- | --- | --- |
| GET | `/api/v1/instruments?query=` | Yes | Search universe |
| GET | `/api/v1/instruments/{id_or_symbol}` | Yes | Instrument profile |

**Search response:** `{ "items": [{ "id", "symbol", "name", "instrument_type" }] }`  
**Detail response:** `{ "id", "symbol", "name", "instrument_type", "exchange?", "currency", "profile?" }`  
**Errors:** `404 NOT_IN_UNIVERSE`, `404 NO_DATA` (distinct codes for AC-7).

---

#### `/watchlist`

| Method | Route | Auth | Purpose |
| --- | --- | --- | --- |
| GET | `/api/v1/watchlist` | Yes | List items |
| POST | `/api/v1/watchlist/items` | Yes | Add instrument |
| DELETE | `/api/v1/watchlist/items/{instrument_id}` | Yes | Remove |

**Add request:** `{ "instrument_id" | "symbol" }`  
**Response:** `{ "items": [...] }` or created item.  
**Validation:** instrument must be supported EQUITY/ETF.  
**Errors:** `404 NOT_IN_UNIVERSE`, `409 ALREADY_ON_WATCHLIST`, `403/401`.

---

#### `/portfolio`

| Method | Route | Auth | Purpose |
| --- | --- | --- | --- |
| GET | `/api/v1/portfolio` | Yes | Book + snapshot |
| POST | `/api/v1/portfolio/holdings` | Yes | Add holding |
| PATCH | `/api/v1/portfolio/holdings/{holding_id}` | Yes | Edit holding |
| DELETE | `/api/v1/portfolio/holdings/{holding_id}` | Yes | Remove holding |

**Add/Patch request:** `{ "instrument_id"|"symbol", "quantity", "average_cost"?, "acquired_on"? }`  
**GET response responsibilities:**

```json
{
  "portfolio": { "id", "base_currency": "USD" },
  "as_of": "timestamptz|null",
  "holdings": [
    {
      "id", "instrument": {}, "quantity", "average_cost", "acquired_on",
      "price": { "value", "currency", "as_of", "stale"|null } | null,
      "market_value": "decimal|null",
      "weight": "decimal|null",
      "unrealised_pnl": "decimal|null",
      "pricing_status": "PRICED|MISSING_PRICE"
    }
  ],
  "totals": {
    "total_priced_market_value": "decimal",
    "concentration": { "largest_weight": "decimal|null", "holding_count": "int" }
  }
}
```

Weights and P&L are **server-computed** via calculation kernel.  
**Errors:** `404`, `400 VALIDATION` (quantity ≤ 0), `409 DUPLICATE_HOLDING`, `409 SECOND_PORTFOLIO` (must not occur if unique enforced), `401/403`.

---

#### `/market-data`

| Method | Route | Auth | Purpose |
| --- | --- | --- | --- |
| GET | `/api/v1/market-data/quotes/{instrument_id_or_symbol}` | Yes | Latest quote |
| GET | `/api/v1/market-data/history/{instrument_id_or_symbol}?from=&to=` | Yes | History for chart |

**Quote response:** `{ "price", "currency":"USD", "as_of", "is_delayed", "source" }` — never labelled live (FR-11).  
**History response:** `{ "adjustment_policy", "points": [{ "session_date", "close", ... }] }`  
**Errors:** `404 NO_DATA`, `401`.

---

#### `/research`

| Method | Route | Auth | Purpose |
| --- | --- | --- | --- |
| GET | `/api/v1/research/{instrument_id_or_symbol}?horizon=` | Yes | Get artifact for lens |
| POST | `/api/v1/research/{instrument_id_or_symbol}/generate` | Yes | Enqueue generation |

**GET response:** `{ "horizon", "status", "body"?, "generated_at"?, "model_version"?, "prompt_version"?, "evidence_ids"? }`  
**POST request:** `{ "horizon": "SHORT"|"MEDIUM"|"LONG" }`  
**POST response:** `{ "artifact_id", "status": "PENDING" }`  
**Errors:** `404`, `422 INVALID_HORIZON`, `409 GENERATION_IN_PROGRESS`, `503 LLM_UNAVAILABLE`.

---

#### `/evidence`

| Method | Route | Auth | Purpose |
| --- | --- | --- | --- |
| GET | `/api/v1/evidence/{evidence_id}` | Yes | Provenance detail |
| GET | `/api/v1/research/artifacts/{artifact_id}/evidence` | Yes | Evidence list for artifact |

**Response:** Evidence fields from §9.  
**Errors:** `404`, `401/403` if user-scoped artifact.

---

#### `/notes`

| Method | Route | Auth | Purpose |
| --- | --- | --- | --- |
| GET | `/api/v1/instruments/{id}/notes` | Yes | List notes |
| POST | `/api/v1/instruments/{id}/notes` | Yes | Create |
| PATCH | `/api/v1/notes/{note_id}` | Yes | Update |
| DELETE | `/api/v1/notes/{note_id}` | Yes | Delete |

**Request:** `{ "body": string }`  
**Errors:** `404`, `400`, `401/403`.

---

## 15. Market-data provider abstraction

### 15.1 Port

```text
MarketDataProvider
  search_symbols(query) -> list[VendorInstrument]
  get_quote(vendor_symbol) -> VendorQuote
  get_price_history(vendor_symbol, start, end) -> list[VendorBar]
  health() -> ProviderHealth
```

### 15.2 Rules

- Domain modules depend on the **port**, not a vendor SDK.
- Adapter maps vendor payloads → normalised `market_quotes` / `market_price_history` / instrument upserts.
- Raw payloads preserved when object storage is configured (`AGENTS.md` rule 7).
- Vendor choice is **D3** (unresolved). **Deferred fallback:** one adapter + recorded fixtures for local/dev; production adapter selected after D3.
- Replacing the vendor must not require changes to portfolio or research domain logic.

### 15.3 Cadence

Delayed or EOD only (A7). Product must not claim real-time (FR-11). Prefer EOD until D3 decides otherwise.

---

## 16. LLM provider abstraction

### 16.1 Port

```text
LlmProvider
  complete(request: StructuredPrompt) -> LlmCompletion
```

Gateway responsibilities (application/infrastructure, not domain maths):

- Prompt/version recording
- Token budgets
- Redaction / data minimisation (D17)
- Schema-constrained outputs
- Persistence of raw completion for audit

### 16.2 Rules

- Only `research` pipeline may call the LLM port.
- Calculation kernel must not import the LLM port.
- Holdings cost basis **must not** be sent by default (D17 proposed).
- Provider must support contractual posture compatible with beta (zero-retention / no-training preferred; **D17**).
- No agent frameworks required in v0.1.

---

## 17. Background worker architecture

### 17.1 Queue

Postgres-backed job table with `FOR UPDATE SKIP LOCKED` (library or thin runner). No Redis required in v0.1.

### 17.2 Job classes (v0.1)

| Job | Trigger | Purpose |
| --- | --- | --- |
| `market_data.ingest_quotes` | Schedule / manual | Refresh quotes |
| `market_data.ingest_history` | Schedule / on-demand | Bars for charts |
| `research.generate` | User POST generate / warm-up | Research pipeline |
| `instruments.sync_universe` | Schedule | Membership refresh (after D4) |

### 17.3 Guarantees

- Idempotent jobs keyed by natural keys (instrument + session_date + feed; or artifact input digest).
- Bounded retries → dead letter with reason.
- Workers are the preferred egress for vendor/LLM credentials; API may read DB only for interactive paths.

---

## 18. Deterministic calculation kernel

### 18.1 Isolation

Package: `atlas.calculation`  
Imports: shared numeric types only. **Forbidden:** FastAPI, SQLAlchemy engines, HTTP, LLM, vendor SDKs, system clock (callers pass as-of).

### 18.2 Specified formulae (must be unit-tested)

```text
market_value = quantity × price

total_priced_market_value = Σ market_value for holdings with valid prices

weight = market_value / total_priced_market_value
         (undefined / null if total_priced_market_value = 0)

unrealised_pnl = (price - average_cost) × quantity
                 (only when average_cost and price are present)
```

### 18.3 Additional derived stats (thin concentration)

- `largest_weight = max(weights)` over priced holdings
- `holding_count = count(holdings)`

Missing prices: holding visible; excluded from weight denominator; explicit `MISSING_PRICE` (FR-16, AC-14).

### 18.4 Non-participation of LLMs

Any path that displays weights/P&L must call the kernel. Tests must prove numbers are not parsed from model text (AC-16).

---

## 19. Error-handling model

| Layer | Behaviour |
| --- | --- |
| Validation | 400 + field details |
| Authn | 401 |
| Authz / tenancy | 403 or 404 |
| Missing instrument/data | Typed codes: `NOT_IN_UNIVERSE`, `NO_DATA`, `MISSING_PRICE` |
| Dependency outage | 503 with explicit stale/unavailable payload where partial data exists |
| Research validation failure | Artifact `REJECTED`; API returns status + user-safe message, not fabricated research |

Principle: **never substitute a fabricated number or profile** (NFR-8, NFR-9, R2).

---

## 20. Logging and observability

| Signal | Requirement |
| --- | --- |
| Logs | Structured JSON; request_id / job_id; **redact** secrets, password hashes, cost basis, note bodies by default |
| Metrics | Request latency/errors; job queue depth; ingest freshness lag; research validation reject rate; LLM token/cost counters |
| Traces | Optional OpenTelemetry on API + worker spans |
| Audit | Auth events; holding mutations; research generate requests |

Never log API keys or raw credentials (`AGENTS.md` Security).

---

## 21. Configuration / environment strategy

| Variable class | Examples | Storage |
| --- | --- | --- |
| Public | `APP_ENV`, `LOG_LEVEL`, `WEB_ORIGIN` | Env |
| Secrets | `DATABASE_URL`, `SESSION_SECRET`, vendor keys, LLM keys | Host secret store / Railway variables — **never committed** |
| Feature | `MARKET_DATA_PROVIDER`, `LLM_PROVIDER`, `AUTH_MODE` | Env |
| Product-gated | Universe list path, retention days | Env / config table |

`.env.example` lists keys without values. Local overrides via `.env` (gitignored).

---

## 22. Security requirements

| Area | Requirement |
| --- | --- |
| Authentication | Per D9; slow hash if passwords; HTTPS only |
| Authorisation | Server-side ownership checks on every user resource |
| Secrets | Not in git, client bundles, or logs |
| Input validation | Pydantic at boundary; length limits on notes/research |
| SQL safety | Parameterised queries / SQLAlchemy bound params only |
| Rate limiting | Per-IP and per-user limits on auth, search, research generate |
| LLM minimisation | Public/structured context only by default; deny cost basis; D17 for holdings/notes |
| Sensitive data | Portfolio holdings confidential; Evidence may be shared instrument-level if not user-private — user notes never shared |
| Headers | HSTS at edge; secure cookies; CSRF for cookie auth |
| Dependency hygiene | Lockfiles; no secrets in CI logs |

---

## 23. Testing strategy

| Category | Covers | PRD acceptance criteria |
| --- | --- | --- |
| Unit — calculation kernel | Formulae in §18 | AC-13, AC-14, AC-15, AC-16, AC-18; NFR-1 |
| Unit — validators | AI output rejection rules | AC-4, AC-21; FR-5, FR-22, FR-25 |
| Unit — instrument type allow-list | Only EQUITY/ETF enabled | AC-5, AC-6, AC-25 |
| Integration — DB/repos | Migrations, FKs, one-portfolio constraint | AC-12, AC-17 |
| API tests | Authn routes, CRUD, error codes | AC-1, AC-2, AC-11, AC-12, AC-22 |
| Authorisation tests | Cross-user denial | AC-1, AC-2; FR-3; NFR-5 |
| Evidence provenance tests | Artifact↔Evidence links; empty sources not READY | AC-20, AC-21; FR-23–25 |
| Unsupported ticker tests | No fabricated profile | AC-7; FR-8 |
| AI-output validation tests | Directive/prediction language filtered | AC-4; FR-5, FR-22 |
| Frontend critical-path tests | Login shell framing; portfolio display; lens empty/pending | AC-3, AC-8–10, AC-19 |
| Exclusion tests | No prediction/decision/broker/options routes | AC-23, AC-24, AC-25 |

Automated tests are **required** for calculation and authorisation when those modules exist (NFR-14). Manual beta scripts may cover remaining UI polish.

---

## 24. Local development architecture

```
docker compose: PostgreSQL (+ optional MinIO)
backend API: uvicorn atlas.main:app
backend worker: python -m atlas.worker
web: next dev
```

- Seed script loads a small fixture universe + price history.
- Market-data and LLM adapters swap to **fixtures/fakes** via env.
- Migrations applied with Alembic on startup or make target.
- No real secrets required for the happy path.

---

## 25. Railway deployment architecture

| Service | Role |
| --- | --- |
| `web` | Next.js production build |
| `api` | FastAPI |
| `worker` | Background jobs |
| `postgres` | Managed PostgreSQL |
| Object storage | Optional S3-compatible (R2 or similar) when raw payload preservation enabled |

- Single region, best-effort availability (NFR-7).
- Secrets via Railway variables.
- Cron → enqueue ingest jobs.
- Documented backup/restore drill before external beta users.

---

## 26. Future extensibility joints

| Future capability | Joint in v0.1 | Explicitly not built |
| --- | --- | --- |
| Market Context | Evidence can later gain `context_id`; shared horizons | UI, tables, API |
| Prediction | Evidence ids; model/prompt version fields; horizon vocabulary | Objects, endpoints, UI |
| Decision | Evidence citation pattern; portfolio id; POD-10 reserved conceptually | Objects, endpoints, UI |
| Options | Extensible `instrument_type`; holding FK to instrument only | Types, UI, validation allow |
| Crypto | Same + future venue calendar `continuous` | Types, UI |
| Paper trading | Instrument + user + portfolio identities | Orders, fills, ledgers |
| Broker integration | Separate future security domain | Credentials, connect UX |

---

## 27. Open product gates (do not invent)

Implementation of the corresponding stages remains blocked or fallback-bound until product owner closes:

| ID | Blocks |
| --- | --- |
| D3 | Production market-data vendor/cadence |
| D4 | Universe cutoff |
| D5 | Cash holding |
| D6 | Cost basis policy beyond optional average |
| D7 | AI corpus richness |
| D9 | Auth mechanism |
| D10 | Retention window (pin Evidence-cited inputs) |
| D17 | LLM transmission of holdings/notes |
| D18 | Canonical multi-asset identifier strategy details |
| D14 | Legal framing copy |

---

## 28. Document control

- Material scope additions that pull §8 exclusions into v0.1 require a new PRD version.
- Engineering changes that alter calculation formulae, Evidence rules, or module boundaries require an update to this specification (v0.2+) and human review for architectural impact (`AGENTS.md` Human approval).
