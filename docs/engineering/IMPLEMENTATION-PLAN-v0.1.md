# Atlas Implementation Plan v0.1

**Status:** Draft engineering plan. Does not authorise scope beyond `docs/product/PRD-v0.1.md`.  
**Date:** 2026-08-27  
**Author:** Atlas Tech Lead (AI assistant; not an autonomous product owner)  
**Related:** `docs/architecture/TECHNICAL-SPECIFICATION-v0.1.md`, `docs/architecture/SYSTEM-ARCHITECTURE-v0.1.md`, `docs/decisions/ADR-001-initial-architecture.md`, `AGENTS.md`

**Changelog**
- 2026-09-11: **SEC / Structured Research-Data Foundation assessment completed and re-verified — documentation only, no ingestion, no external source contacted, no migration.** Vendor-independent architecture assessment for the D7 research corpus boundary (SEC filings + structured fundamentals), explicitly **not** Stage 13 market-data integration. Finding: Stage 8 is a sound foundation because Evidence writes already choke on NFR-13 temporal validation and the pipeline refuses partial Evidence on temporal failure. Three real gaps remain: **no source-document identity** (only nullable `source_url` — does not satisfy D7's document-id + section locator), **no issuer identity** separate from Atlas instrument UUID (ticker-based matching is unsafe), and a **job queue with no RUNNING reaper / no backoff / research never retries**. Central modelling rule: filings and fundamentals are **two ports**, not one; fundamental facts must be **append-only with the source publication instant in the key** so restatements cannot reintroduce look-ahead bias. Recommended sequence (none authorised): queue hardening → Evidence vocabulary/temporal DB CHECKs → issuers + CONFIRMED links → source_documents + raw retention → parsed sections with `parser_version` → Evidence `source_document_id`/`section_ref` → fundamental facts → amendment lineage → **separately authorised** real SEC client. Document: `docs/engineering/SEC-STRUCTURED-DATA-FOUNDATION-ASSESSMENT.md`. **No production code, model, seed, test, credential, provider, or migration changed. No SEC/EDGAR endpoint contacted. No filing downloaded. PRD and ADR-001 unmodified. D7 unchanged (already CLOSED). Stage 13 not started. D5, D6, D8, D10, D11, D12, D16, D17 remain OPEN.**
- 2026-08-28: **Stage 13 pre-implementation remediation completed — engineering hardening only. Stage 13 is NOT started and remains unauthorised.** Removed the pre-flight blockers that made enabling a metered market-data provider unsafe or wasteful, with no vendor integration of any kind: no Massive, no Twelve Data, no credentials, no vendor configuration, no real provider call, no real instrument or SEC ingestion. **PF-01 (quote N+1) closed:** the vendor-neutral `MarketDataProvider` port gains `get_quotes`, `MarketDataService.get_quotes_for_instruments` resolves a whole portfolio or watchlist in **one** provider operation, and `PortfolioService`/`WatchlistService` use it — proven by tests that a 30-holding portfolio triggers one batch call and zero per-holding calls. Instrument detail deliberately still requests one instrument. A **read-through quote cache** over the existing `market_data.market_quotes` table is available via `MARKET_DATA_QUOTE_CACHE_TTL_SECONDS` (default `0` = disabled; TTL measured on `observed_at`, never on the vendor's `as_of`); **no Redis, no new table, no new infrastructure**. **PF-02 (ticker rename / identity split) closed:** instrument upsert no longer resolves identity by symbol. A new fail-closed ingestion contract (`InstrumentIngestionRecord`, `InstrumentRepository.upsert_ingested`, `InstrumentService.ingest`) keeps the **Atlas UUID canonical**, treats symbol as a lookup key only, refuses to let a provider identifier become Atlas identity, permits a rename **only** with an explicit canonical id, and **quarantines** ambiguous updates (`InstrumentIdentityUnresolvedError` / `InstrumentIdentityConflictError`) instead of creating a second instrument that would split holdings, watchlist, notes, quotes, history, research and Evidence. No corporate-actions engine and no rename feed were invented. **Quote persistence (PF-04/PF-03):** `append_quote` no longer discards `cadence`, `provider_native_as_of` or provider metadata on the round trip, and `market_quotes` is confirmed safe for repeated delayed observations from one source (append-only, no unique key). **No migration 0003 was created** — none is required for this remediation; the additive columns that would make persistence fully lossless are documented as a proposal requiring approval. **Freshness (PF-06):** the 7-day global threshold is replaced by an explicit cadence-aware v0.1 policy distinguishing *delayed-but-expected* (`CURRENT`), `LAGGING`, `STALE` and `MISSING`; 15-minute-delayed data is never called stale. The public availability vocabulary is unchanged. **Provider errors (PF-05):** the blanket `except Exception` is refined into provider-unavailable, timeout/network, malformed-response (502 `PROVIDER_RESPONSE_INVALID`, a data fault rather than an outage), unsupported-instrument and missing-data; error messages are fixed safe strings and logs record exception *types*, never payloads or secrets. **PF-10 closed:** `worker.py` and `api/deps.py` both resolve the provider through one factory, so a configuration-only rollback to fixtures applies to both. **Fixture labelling:** the hard-coded frontend fixture warning is gone; the non-production notice is driven by provider capability metadata (`ProviderHealth.is_production`) surfaced on instrument detail, so a production provider cannot inherit a fixture warning, rollback restores the warning automatically, and no provider name is hard-coded in the UI. **D9 status corrected** below (D9 is **CLOSED**: email/password + Atlas-managed sessions); historical changelog snapshots left intact and the Product Owner register remains authoritative. **No product decision was closed or changed: D3's vendor stays preferred/provisional, and D5, D6, D8, D10, D11, D12, D16 remain open. PRD and ADR-001 unmodified.** Validation: ruff, ruff format, mypy (136 files), 430 backend tests (44 new), ESLint, `tsc --noEmit`, 65 frontend unit tests, production build, `alembic current`/`heads` single head, `docker compose config`. New document: `docs/engineering/STAGE-13-PREIMPLEMENTATION-REMEDIATION.md`. Stage 12/12.1 results unchanged.
- 2026-08-28: **D3 vendor evaluation revised after Product Owner review — documentation only, no code.** **Freshness remains CLOSED at 15-minute delayed** and **D4 remains CLOSED** at all major-exchange US common stocks and ETFs. The **preferred vendor changes from Alpaca to Massive**, status **PROVISIONAL / PENDING commercial confirmation**. Required entitlement stated precisely: **customer-facing display/redistribution rights + broad/full US market coverage + 15-minute delayed data** — all three, or the plan does not satisfy Atlas. Official findings recorded: **Massive Business $2,499/month baseline**; **Massive Full Market Delayed $499/month add-on** for 15-minute delayed trades/quotes from **every US exchange** (≈ $2,998/month list combined); Massive **explicitly distinguishes customer-facing commercial/display use from individual plans**; Massive advertises **startup discounts up to 50% for the first year, subject to qualification** (not assumed). **Twelve Data Venture $499/month with external display access** and **Enterprise $1,099/month with external distribution**, but its **default US feed is ≈5% of total US market activity** and full-market coverage requires **additional licensing/direct contact**, so it **fails D4 as sold** — retained as primary fallback only, full-market cost unknown. **Tiingo** supports commercial/display redistribution but its **EOD + IEX** redistribution **does not satisfy D4** — retained as a **history-only** fallback. **Alpaca is withdrawn as preferred and recorded as not suitable for Atlas's user-facing redistribution model**; the earlier preference had judged it on technical suitability and coverage while leaving the display-entitlement question open. The document now explicitly separates **technical suitability**, **commercial/display entitlement**, **full-market coverage** and **actual vendor selection**, which are four different questions a vendor can pass or fail independently. **No vendor is finally selected, no subscription has been purchased, no Massive adapter has been implemented, and an individual/non-commercial plan must never be used for Atlas user-facing data.** Because the `MarketDataProvider` port isolates the vendor, changing the preferred vendor required **zero code change** — no adapter, no credentials, no configuration surface; `FixtureMarketDataProvider` remains the default non-production development provider. Updated document: `docs/engineering/MARKET-DATA-VENDOR-EVALUATION.md`. **PRD, ADR-001 and the Product Owner decision register deliberately unmodified — the register is NOT updated to say Massive is finally selected. No production provider code was written. Stage 13 not started and not authorised by this pass. D5, D6, D8, D9, D10, D11, D12, D16, D17 and D18 remain OPEN.**
- 2026-08-28: **D18 schema-impact assessment completed — documentation only, no code, no migration.** D18 is now **formally approved**: Atlas uses an internal UUID as canonical instrument identity; identity metadata is instrument type, venue where applicable, and symbol; provider-specific identifiers are **separate mappings** that must not replace the Atlas UUID; the model must stay extensible to options, crypto and future classes. Assessment finding: **the Stage 2 schema already satisfies the load-bearing half of D18** — `instruments.instruments.id` is a surrogate UUID PK, all **seven** referencing foreign keys (holdings, watchlist_items, market_quotes, market_price_history, research_artifacts, evidence, notes) use that UUID, **no table denormalises `symbol`**, no vendor identifier is a key anywhere, and `instrument_type` is deliberately open `TEXT` guarded by an existing schema test. **No foreign key, no data migration and no identity rewrite is required.** Three additive gaps identified: (1) `uq_instruments_symbol` is globally scoped to symbol alone — correct for EQUITY/ETF, wrong for options/crypto; (2) venue exists only as nullable free-text `exchange` with no vocabulary and no role in uniqueness; (3) provider identifiers are not modelled at all — `MarketDataService` passes `instrument.symbol` as `vendor_symbol`, silently assuming Atlas symbol == vendor symbol. Recommended (**not implemented**): add nullable `venue_mic` (ISO 10383), replace the global unique constraint with a `(instrument_type, coalesce(venue_mic,''), symbol)` identity key **plus** a partial unique index on `symbol WHERE instrument_type IN ('EQUITY','ETF')` to preserve v0.1 bare-ticker resolution, and create `instruments.instrument_provider_identifiers` **empty** with validity windows and partial unique constraints. `instrument_type` stays open TEXT and **must not** become an enum. **EQUITY and ETF remain the only v0.1 user-facing types; options and crypto are not implemented and remain application-layer-rejected — only structural extensibility is assessed.** Known open gaps recorded rather than fixed: symbol is still the repository upsert key, so a ticker rename would split a user's position (D18 does not resolve this); and instrument merge has unresolved Evidence-provenance consequences. New document: `docs/engineering/D18-SCHEMA-IMPACT.md` (current schema, constraints, FKs, symbol/fixture/provider assumptions, per-module impact, recommended schema, migration plan, backwards compatibility, test changes, 9 risks, 10 genuinely unresolved questions). **No production code, model, seed, test, frontend or migration was changed. PRD and ADR-001 deliberately unmodified. D3/D4/D7/D9/D14/D17 unchanged; no additional provider selected. Stage 13 not started and not authorised by this pass. D5, D6, D8, D9, D10, D11, D12, D16 and D17 remain OPEN.**
- 2026-08-28: **D3 vendor evaluation completed — documentation only, no code.** Freshness is now narrowed and **CLOSED as 15-minute delayed** market data (previously "delayed" unqualified). **Alpaca Market Data API** is recorded as the **preferred vendor**, on the **delayed SIP** feed (the US SIP / all-US-exchange consolidated tape), chosen over Massive, Twelve Data and Tiingo primarily because it offers an explicit consolidated delayed-SIP product rather than an aggregated or single-venue feed. **Selection is PROVISIONAL:** it is not final until commercial/display licensing for Atlas is explicitly confirmed. **A personal/individual Alpaca subscription must not be assumed to permit user-facing Atlas display or redistribution**, and **no production Alpaca integration may be implemented** until that entitlement question is confirmed — no adapter, no credentials, no configuration surface. The `MarketDataProvider` port is **unchanged and stays vendor-agnostic**, `FixtureMarketDataProvider` remains the default non-production development provider, and Alpaca — if approved — is implemented **only as an adapter behind the existing port**, so the provisional status carries no architectural debt. New document: `docs/engineering/MARKET-DATA-VENDOR-EVALUATION.md` (requirements, four vendor evaluations, licensing/display caveat, recommendation, the outstanding procurement question, architectural consequence). Register updated: `docs/decisions/PRODUCT-OWNER-DECISIONS.md`. **PRD and ADR-001 deliberately unmodified. No market-data vendor code was written. Stage 13 not started and not authorised by this pass. D5, D6, D8, D9, D10, D11, D12, D16, D17 and D18 remain OPEN.**
- 2026-08-28: **Stage 12.1 (Acceptance Cleanup) completed — defect remediation on the existing v0.1, not a new stage and not a scope expansion.** Closed **D-05**: the NFR-13 look-ahead invariant `source_published_at <= captured_at` is now enforced deterministically at the Evidence/research boundary (new `atlas.modules.evidence.domain.temporal`, enforced in `SqlAlchemyEvidenceRepository.create` as a persistence choke point and pre-checked across the whole Evidence set in `ResearchPipeline`, which marks the artifact `REJECTED` with safe reason codes and writes no partial Evidence). Defined behaviour for missing (permitted, stays `NULL`), malformed, naive (rejected — never assumed UTC), timezone-differing (compared in UTC), equal (permitted) and future-dated (rejected) timestamps; **no publication timestamp is invented and `captured_at` is never substituted**. Real SEC ingestion deliberately **not** implemented. Closed **D-03** properly: the Stage 12 fix had missed the global job queue, so 8 tests still failed against a non-empty database (reproduced: 8 failed / 378 passed); replaced count-based queue assertions with an artifact-scoped draining helper (`tests/integration/job_helpers.py`), scoped Stage 4 market-data counts to the instrument under test, and removed fixed test emails — **no assertion was weakened**. Closed **D-12** (`error.tsx` / `not-found.tsx`). Reduced **D-09**: skip link + focusable `<main>`, holdings-table caption, keyboard-reachable named scroll region, labelled summary section, persistent `aria-live` regions, post-delete focus management, chart data-table fallback, small-screen breakpoints; 14 new frontend regression tests. Cleaned the development-database verification residue (throwaway account, pending job, verification-only Evidence removed; 7 fixture instruments preserved; **no database data committed**). Acceptance re-run on **two database states** — clean (State A) and deliberately populated with unrelated users/holdings/watchlist/notes/Evidence/artifacts/pending jobs (State B) — **386 backend tests pass identically in both**, plus 70 J1–J9/acceptance and 33 security tests in each. Validation: ruff, ruff format, mypy (135 files), ESLint, `tsc --noEmit`, 60 frontend unit tests, production build, `alembic current`/`heads` single head, clean migration from empty, `docker compose config`. **NFR-13 moves PARTIAL → PASS**; totals 81 PASS/2 PARTIAL → **82 PASS/1 PARTIAL** (NFR-11, which stays honestly PARTIAL — three items documented as out of v0.1 scope rather than marked PASS). **No product decision was closed: D5, D6, D8, D9, D10, D11, D12, D16, D17, D18 remain open.** No new product capability, no vendor selected, no news, no ML, no alerts. Verdict remains **CONDITIONAL ACCEPT** with one fewer condition. **Stage 13 not started and not authorised by this pass.** See `docs/engineering/STAGE-12.1-ACCEPTANCE-CLEANUP.md` and `docs/engineering/STAGE-12-ACCEPTANCE-TESTING.md` §19.
- 2026-08-28: **Product-owner decisions recorded — D14=A, D3=B, D4=B, D7=B.** New append-only register at `docs/decisions/PRODUCT-OWNER-DECISIONS.md` (PRD and ADR-001 deliberately unmodified; the PRD remains the historical acceptance authority). D14=A: Atlas v0.1 is an informational research tool, not investment advice. D3=B: delayed market data, never presented as live/real-time; **vendor deliberately not selected** — vendor evaluation remains an open implementation task. D4=B: all major-exchange US common stocks and ETFs, subject to actual vendor coverage/licensing. D7=B: structured market/fundamental data + SEC filings; **no news** without separate approval. Following D14, the Stage 12 AC-3/FR-4 gap (defect D-04) was closed with the minimum framing change: framing now renders as an in-shell banner above main content on every screen (plus the existing footer), D14 hedge copy removed, three regression tests added. Re-verified against the running application (browser, unscrolled, five authenticated screens) — **AC-3 and FR-4 are now PASS; all 25 acceptance criteria PASS**. Stage 12 totals 79 PASS/4 PARTIAL → **81 PASS/2 PARTIAL** (NFR-11 accessibility, NFR-13 look-ahead). Verdict remains **CONDITIONAL ACCEPT**: NFR-13 (defect D-05, unvalidated `source_published_at`) must close before any real SEC-filings corpus is ingested under D7, and production data quality stays unproven until a D3 vendor exists. **D5, D6, D8, D9, D10, D11, D12, D16, D17, D18 remain open.** No new product capability. Stage 13 not started. See `docs/decisions/PRODUCT-OWNER-DECISIONS.md` and `docs/engineering/STAGE-12-ACCEPTANCE-TESTING.md` §18.
- 2026-08-28: Stage 12 (Testing / acceptance) completed. Full PRD v0.1 acceptance audit: 83 requirements audited (FR-1–26 + FR-8a, FR-N1–N6, NFR-1–16, AC-1–25, J1–J9) — 79 PASS, 4 PARTIAL, 0 FAIL, 0 BLOCKED. No new product capability. Verdict: **CONDITIONAL ACCEPT**. One P1 defect found and fixed (FR-18 corporate-action responsibility copy was entirely missing); two P2 defects fixed (inert UI prohibited-language guard now wired to the rendered research body; five non-hermetic tests scoped so the suite is green against a non-empty database); search rate-limit regression test added. PARTIAL items: AC-3/FR-4 framing placement (blocked on **D14**), NFR-13 look-ahead (unenforced `source_published_at`; fixture corpus uses a frozen constant), NFR-11 accessibility gaps. Added `test_zz_stage12_acceptance.py` (69 tests) and `test_zz_stage12_performance.py` (2 tests). Backend 294 → 365 tests; frontend 41 → 43. Clean-database install verified. D3/D4/D5–D10/D14/D17/D18 remain open. See `docs/engineering/STAGE-12-ACCEPTANCE-TESTING.md`. Recommended next step: **human product-owner review + close D14/D3/D4/D7 before Stage 13 (Railway deployment)**.
- 2026-08-28: Stage 11 (Security hardening) implemented. CSRF fail-closed when session cookie present; auth XFF no longer trusted by default; per-user search/generate rate limits; security headers (API + Next.js); OpenAPI disabled outside local/test; safe 500 handler; log redaction; research/Evidence ownership tightened (no NULL-owner leak); LLM egress denylist; pipeline derives IDs from artifact; portfolio NaN/magnitude guards; Stage 11 security regression tests. No new product capabilities. D3/D4/D5–D10/D14/D17/D18 remain open. See `docs/engineering/STAGE-11-SECURITY-HARDENING.md`. Recommended next implementation stage: **Stage 12 (Testing / acceptance)**.
- 2026-08-28: Stage 10 (Frontend integration) implemented. Shared `AppShell` navigation (Home / Instruments / Watchlist / Portfolio), framing chrome, home workspace summaries, SVG price history chart, research PENDING polling, honest J9 error mapping, accessibility basics, expanded frontend unit tests, and `test_zz_stage10_journeys` API smoke for User A/B isolation. No new product capabilities. No Predictions/Decisions/Market Context/alerts/trading. D3/D4/D5–D10/D14/D17/D18 remain open. See `docs/engineering/STAGE-10-FRONTEND-INTEGRATION.md`.
- 2026-08-28: Stage 9 (Private Ticker Notes) implemented. Authenticated CRUD on Stage 2 `notes.notes`; ownership from session principal; InstrumentService EQUITY/ETF validation; body trim/non-empty/8k max; instrument-page private notes UI. Notes never sent to ResearchProvider/LLM (D17 fallback). No new migration. No AI summarisation/scoring/Predictions/Decisions. D3/D4/D5–D10/D14/D17/D18 remain open. See `docs/engineering/STAGE-9-NOTES.md`.
- 2026-08-28: Stage 8 (Research + Evidence) implemented. First-class Evidence and Research Artifacts on Stage 2 tables; SHORT/MEDIUM/LONG lenses; FixtureResearchProvider + fixture corpus (D7/D17 open — not production LLM/corpus); deterministic validation; Postgres `research.generate` jobs + worker; authenticated `/api/v1/research` + `/api/v1/evidence`; instrument-page lenses + provenance UI. No new migration. No Predictions/Decisions/Notes/Market Context. D3/D4/D5–D10/D14/D17/D18 remain open. See `docs/engineering/STAGE-8-RESEARCH-EVIDENCE.md`.
- 2026-08-27: Stage 6 (Portfolio foundation) implemented, including calculation-kernel snapshot fields that the plan listed under Stage 7. One long-only USD portfolio per user on Stage 2 `portfolio.portfolios` / `portfolio.holdings`; authenticated holdings CRUD; InstrumentService EQUITY/ETF validation; MarketDataService quote enrichment; deterministic market value / weights / unrealised P&L vs average cost / thin concentration via `atlas.calculation`; `/portfolio` UI. No new migration. No cash/tax lots/orders. D3/D4/D5–D10/D14/D17/D18 remain open. See `docs/engineering/STAGE-6-PORTFOLIO.md`.
- 2026-08-27: Stage 5 (Watchlist) implemented. Authenticated add/list/remove on Stage 2 `watchlist.watchlist_items` with ownership from session principal, InstrumentService EQUITY/ETF validation, MarketDataService quote enrichment, and a minimal `/watchlist` + instrument add/remove UI. No alerts. No new migration. D3/D4/D5–D10/D14/D17/D18 remain open. See `docs/engineering/STAGE-5-WATCHLIST.md`.
- 2026-08-27: Stage 4 (Instruments + market data abstraction) implemented. Instrument search/detail and market-data quote/history APIs are authenticated. `MarketDataProvider` port + `FixtureMarketDataProvider` (`fixture-dev`) supply deterministic delayed/EOD development data — **not** production market data. D3/D4/D18 remain open. See `docs/engineering/STAGE-4-MARKET-DATA.md`.
- 2026-08-27: Stage 3 (Identity / authentication) implemented. D9 remains open; v0.1 uses the Tech Spec deferred fallback (email/password + Argon2id + server-side httpOnly session cookies) behind an `AuthProvider` port. Routes: `POST/GET /api/v1/auth/{register,login,logout,me}`. In-process auth rate limiting only (no Redis). Distributed rate limiting documented as a security follow-up.
- 2026-08-27: Stage 2 (Database + Migrations) implemented. Alembic revision `0002_stage2_research_foundation` follows `0001_stage1_baseline`. Schema follows Technical Specification §6. Product HTTP APIs are not part of this stage.

**Rules for this plan:**

- Do not implement product features until the stage’s acceptance criteria are clear (they are, per PRD + Tech Spec).
- Do not invent answers to open PRD §7 decisions; use labelled deferred fallbacks from the Tech Spec.
- Do not introduce microservices, recommendations, predictions, trading, broker integration, options, crypto, alerts, or Market Context UI.
- Do not use an LLM for portfolio calculations.
- No application code is created by the act of writing this plan.

---

## 0. Overview

Atlas v0.1 is delivered in **fourteen stages (0–13)**. Each stage has an objective, dependencies, expected files/modules, tasks, tests, acceptance criteria, and definition of done.

**Recommended first implementation stage after docs approval:** **Stage 0 (Repository/bootstrap)**, then **Stage 1**.

### Parallelism map

```
Stage 0 ──▶ Stage 1 ──▶ Stage 2 ──▶ Stage 3 ──┬──▶ Stage 4 ──┬──▶ Stage 5
                                              │             ├──▶ Stage 6 ──▶ Stage 7
                                              │             └──▶ (profile reads)
                                              │
                                              └──▶ Stage 9 (notes; after instruments exist)
                                                         │
Stage 4 + Evidence ports ──▶ Stage 8 (research + evidence)
Stage 5–9 APIs stable ──▶ Stage 10 (frontend)
Stage 10 + hardening ──▶ Stage 11 ──▶ Stage 12 ──▶ Stage 13
```

| Can overlap | Notes |
| --- | --- |
| Stages 5, 6, 9 | After Stage 4 (instruments exist); Stage 7 needs Stage 6 |
| Stage 8 | After Stage 4 + Stage 2; ideally after Evidence table from Stage 2 |
| Stage 10 | Can start shell/auth UI after Stage 3; full integration after 5–9 |
| Stage 11 | Security hardening can begin once APIs exist; complete before Stage 13 |

---

## Stage 0 — Repository / bootstrap

### Objective

Establish the modular-monolith repository shape, tooling, and empty package boundaries without product features.

### Dependencies

- None (docs already present).
- Human acknowledgment of Tech Spec layout (resolves empty `services/*` microservice-shaped scaffold — System Architecture C-01).

### Files / modules expected

- `backend/pyproject.toml`, `backend/atlas/__init__.py`
- `backend/atlas/{main,worker,config,shared,calculation,modules,api,application,infrastructure}.py` stubs or packages
- `apps/web` package.json scaffold (Next.js App Router)
- `docker-compose.yml` (Postgres)
- `.env.example`, Makefile or task runners
- Updated `README.md` with local run instructions
- CI stub (lint/test placeholders)

### Implementation tasks

1. Create `backend/` Python package layout per Tech Spec §2.
2. Mark/repurpose empty `services/*` so they are not mistaken for microservices (move into `backend/` or document as deprecated paths removed).
3. Initialise Next.js App Router TypeScript app under `apps/web`.
4. Add Docker Compose for PostgreSQL.
5. Add `.env.example` without secrets.
6. Add baseline lint/format/typecheck tooling (Ruff, mypy config, ESLint/tsc).

### Tests

- Tooling smoke: `ruff`, `mypy` (may be empty pass), `tsc --noEmit` on web scaffold.

### Acceptance criteria

- A new engineer can clone, copy `.env.example`, start Postgres, and see documented commands for API/web (even if apps are hello-world).
- Repository no longer presents `services/ml|quant|research` as separate deployable products.

### Definition of done

- Layout merged; README updated; no secrets committed; no product domain logic yet.

---

## Stage 1 — Application skeleton

### Objective

Runnable FastAPI app and Next.js shell with health endpoints and shared error/logging middleware — still no domain features.

### Dependencies

- Stage 0

### Files / modules expected

- `atlas/main.py` FastAPI factory
- `atlas/api/health.py`
- `atlas/config/settings.py`
- `atlas/infrastructure/logging.py`
- `apps/web` root layout with placeholder framing chrome (disclaimer text can be stub pending D14)

### Implementation tasks

1. FastAPI app with `/health` and `/ready` (DB optional until Stage 2).
2. Settings loaded from environment.
3. Structured logging middleware with request ids.
4. Next.js app shell route; server/client boundary documented in code comments or short `apps/web/README`.
5. CORS/cookie settings wired for local web↔API.

### Tests

- API health test.
- Web builds successfully.

### Acceptance criteria

- `GET /health` returns 200 locally.
- Web loads a page without calling vendor/LLM APIs.

### Definition of done

- Skeleton runnable in Compose; CI builds API + web.

---

## Stage 2 — Database + migrations

### Objective

Create Alembic migrations for the v0.1 schema (Tech Spec §6). No business endpoints yet beyond readiness checks.

### Dependencies

- Stage 1

### Files / modules expected

- `backend/alembic/`
- Migration(s) for: `users`, `sessions` (or auth placeholders), `portfolios`, `instruments`, `holdings`, `watchlist_items`, `market_quotes`, `market_price_history`, `evidence`, `research_artifacts`, `research_artifact_evidence`, `notes`, `jobs`
- SQLAlchemy metadata / table definitions under infrastructure

### Implementation tasks

1. Configure Alembic against settings `DATABASE_URL`.
2. Implement UUID PKs, UTC timestamps, FKs, indexes, one-portfolio-per-user unique constraint.
3. Extensible `instrument_type` column with v0.1 allow-list enforced in app layer (not a forever-closed DB enum).
4. `/ready` checks DB connectivity.
5. Document that prediction/decision/market_context/orders/fills/broker tables are intentionally absent.

### Tests

- Migration up/down on clean DB.
- Constraint test: second portfolio for same user fails.
- FK integrity smoke tests.

### Acceptance criteria

- Fresh DB reaches schema head via migrations alone.
- Required tables exist; excluded tables do not.

### Definition of done

- Migrations reviewed; no raw SQL applied outside Alembic in docs/scripts for prod paths.

---

## Stage 3 — Identity / authentication

### Objective

Register, login, logout, `GET /auth/me`, session enforcement. Mechanism follows D9 or Tech Spec deferred fallback.

### Dependencies

- Stage 2
- **Product gate:** D9 preferred; deferred fallback permitted if explicitly accepted for private beta.

### Files / modules expected

- `modules/identity/`
- `api/auth.py`
- Auth provider port + session adapter
- Password hashing (if applicable)

### Implementation tasks

1. Implement identity module and auth routes per Tech Spec §14 `/auth`.
2. Protect a sample authenticated route.
3. Enforce HTTPS-oriented cookie flags in non-local env.
4. Rate-limit auth endpoints (basic).

### Tests

- Register/login/logout API tests.
- Authorisation: unauthenticated access denied (AC-2 foundation).
- Password not stored plaintext (if password mode).

### Acceptance criteria

- AC-1 (empty owned watchlist/portfolio once those exist — portfolio auto-create may land in Stage 6; here ensure user isolation of identity).
- AC-2 sign-out behaviour for authenticated routes.

### Definition of done

- Auth works end-to-end against API; secrets only in env; NFR-4 posture documented.

### Status (2026-08-27)

**Implemented** using the Tech Spec §13.1 deferred fallback (D9 still open):

- `AuthProvider` + `SessionTokenStore` ports; email/password adapter isolated under `infrastructure/identity/`
- Argon2id password hashes; HMAC session token hashes in `identity.sessions`
- httpOnly `atlas_session` cookie (`Secure` outside local/test; `SameSite=Lax`)
- Origin/Referer CSRF check for mutating requests; in-process per-IP rate limits on register/login
- Minimal Next.js register/login/logout + `/auth/me` wiring
- **Security follow-up (not in Stage 3):** distributed/multi-replica rate limiting (Redis or edge), idle-timeout sessions, password reset / magic-link when D9 closes

---

## Stage 4 — Instruments + market data abstraction

### Objective

Instrument search/profile and market-data port with one fake/fixture adapter and schema writes for quotes/history. Vendor-agnostic so D3 can swap adapters later.

### Dependencies

- Stage 2 (Stage 3 for authenticated routes)

### Files / modules expected

- `modules/instruments/`
- `modules/market_data/`
- `infrastructure/market_data/fake_provider.py` (+ optional stub for future vendor)
- `api/instruments.py`, `api/market_data.py`
- Seed fixtures for a few EQUITY/ETF symbols

### Implementation tasks

1. Instrument CRUD-from-ingest / read APIs.
2. `MarketDataProvider` port + fake adapter returning USD delayed/EOD-shaped data.
3. Persist quotes and history; expose GET quote/history.
4. Unsupported symbol → `NOT_IN_UNIVERSE` / `NO_DATA` (no fabricated profile).
5. Allow only EQUITY/ETF in v0.1 validation.

### Tests

- Search/detail API tests (AC-5, AC-6).
- Unsupported ticker tests (AC-7).
- Provider swap test: domain code works against fake provider interface.
- Quote response includes as_of and never “live” (AC-9, AC-10).

### Acceptance criteria

- FR-6–FR-11 foundations met with fixture data.
- Replacing fake provider with another adapter does not require portfolio/research domain edits.

### Definition of done

- Authenticated instrument + market-data APIs green in CI with fixtures.
- D3 still open; production vendor not hard-coded into domain.
- **Completed 2026-08-27** with fixture provider (`fixture-dev`). See `docs/engineering/STAGE-4-MARKET-DATA.md`.

---

## Stage 5 — Watchlist

### Objective

Authenticated watchlist add/list/remove with persistence.

### Dependencies

- Stage 3, Stage 4

### Files / modules expected

- `modules/watchlist/`
- `api/watchlist.py`

### Implementation tasks

1. Implement watchlist endpoints and ownership checks.
2. Reject unsupported instruments.
3. Unique (user, instrument) constraint handling.

### Tests

- AC-11 persistence add/remove.
- Cross-user isolation.

### Acceptance criteria

- FR-12 satisfied.

### Definition of done

- API complete with ownership enforcement, instrument validation, and quote enrichment.
- Minimal authenticated watchlist UI (`/watchlist` + add/remove on instrument detail).
- Integration tests for persistence and cross-user isolation.
- No alerts; no portfolio; no research/AI.

---

## Stage 6 — Portfolio

### Objective

One long-only USD portfolio per user; holdings CRUD with optional average cost and acquired date.

### Dependencies

- Stage 3, Stage 4

### Files / modules expected

- `modules/portfolio/`
- `api/portfolio.py`
- Auto-create portfolio on first user use

### Implementation tasks

1. Enforce one portfolio per user.
2. Add/edit/delete holdings; validate quantity > 0; EQUITY/ETF only.
3. Do not auto-apply corporate actions; copy/help string can be API field or doc for UI (FR-18).
4. Ownership checks on every mutation.

### Tests

- AC-12 persistence.
- AC-17 cannot create second portfolio.
- AC-25 options/crypto rejected.
- Authz cross-user denial.

### Acceptance criteria

- FR-13, FR-14, FR-18 (behaviour) met at API layer.

### Definition of done

- Holdings CRUD complete without requiring calculation kernel (raw book GET allowed without weights until Stage 7).

### Status (2026-08-27)

**Implemented** (and calculation snapshot fields delivered with this stage per Stage 6 implementation request):

- Get-or-create one USD portfolio per user on Stage 2 schema (no new migration)
- Holdings add/edit/delete; quantity > 0; optional average cost + acquired-on
- Ownership from session principal; cross-user access → 404
- EQUITY/ETF via InstrumentService; duplicate holding → 409
- `atlas.calculation` kernel for market value, weights, unrealised P&L vs cost, concentration
- MarketDataService enrichment with honest MISSING_PRICE / provider-unavailable handling
- Next.js `/portfolio` page (manually maintained framing; no trading/recommendation UI)
- See `docs/engineering/STAGE-6-PORTFOLIO.md`

---

## Stage 7 — Portfolio calculation kernel

### Objective

Isolated deterministic kernel and portfolio snapshot API fields: market value, weights, unrealised P&L, concentration.

### Dependencies

- Stage 6; quotes from Stage 4

### Files / modules expected

- `atlas/calculation/` pure functions
- Application service joining holdings + quotes
- Snapshot fields on `GET /portfolio`

### Implementation tasks

1. Implement exact formulae from Tech Spec §18.
2. Exclude missing prices from weight denominator; mark `MISSING_PRICE`.
3. Ensure no LLM import in calculation package (enforced by test or import-linter).
4. Thin concentration: largest weight + holding count (FR-19).

### Tests

- Unit tests for each formula (AC-13, AC-14, AC-15, AC-18).
- AC-16: weights not sourced from model text.
- Property-style tests: weights of priced book sum to 1 (within Decimal rules).

### Acceptance criteria

- FR-15–FR-17, FR-19, NFR-1, NFR-16 satisfied.

### Definition of done

- Calculation package has zero I/O; API snapshot uses kernel only.

### Status (2026-08-27)

**Satisfied by Stage 6 delivery** — `atlas.calculation.portfolio` + portfolio snapshot on `GET /api/v1/portfolio`. No separate Stage 7 code drop required unless product expands concentration/risk later. Recommended next implementation stage: **Stage 8 (Research + Evidence)** or **Stage 9 (Notes)**.

---

## Stage 8 — Research + Evidence

### Objective

Async sourced-summarisation pipeline with Evidence persistence and horizon lenses (SHORT/MEDIUM/LONG per POD-4).

### Dependencies

- Stage 2, Stage 4
- **Product gates:** D7 (corpus), D17 (LLM data rules), D10 (retention) — use Tech Spec fallbacks if explicitly deferred.
- LLM provider port with fake provider for CI.

### Files / modules expected

- `modules/research/`
- `modules/evidence/`
- `infrastructure/llm/`
- Worker job `research.generate`
- `api/research.py`, `api/evidence.py`
- Output validators (reject recommendations/predictions/unsourced claims)

### Implementation tasks

1. Implement pipeline: acquire → normalise → extract Evidence → generate → validate → persist.
2. LLM receives only supplied/source-backed context.
3. READY artifacts require ≥1 Evidence link; empty sources cannot be shown as sourced research.
4. Reject unqualified recommendation/prediction behaviour.
5. Async pending status on generate.
6. Provenance endpoints (AC-20).

### Tests

- Evidence provenance tests (AC-20, AC-21).
- AI-output validation tests (AC-4).
- Horizon parameter tests (AC-19).
- Fake LLM integration test for happy path + reject path.
- Ensure calculation kernel untouched by this stage’s imports.

### Acceptance criteria

- FR-20–FR-25 foundations met with fixture corpus/LLM.
- No Prediction/Decision objects created.

### Definition of done

- Research works with fakes in CI; production LLM adapter selectable via config after D17/D7.

**Status: Implemented (2026-08-28).** Delivered via `ResearchProvider` + `FixtureResearchProvider` / fixture corpus (not `infrastructure/llm/` production adapter — D7/D17 open). Worker entrypoint processes `research.generate`. See `docs/engineering/STAGE-8-RESEARCH-EVIDENCE.md`. **Stage 9 (Notes) is implemented** — see Stage 9 status below.

---

## Stage 9 — Notes

### Objective

Private ticker notes CRUD.

### Dependencies

- Stage 3, Stage 4

### Files / modules expected

- `modules/notes/`
- `api/notes.py`

### Implementation tasks

1. Create/list/update/delete notes with timestamps.
2. Ownership enforcement.
3. Do not feed notes to LLM by default (D17 fallback).

### Tests

- AC-22.
- Authz isolation.

### Acceptance criteria

- FR-26 satisfied.

### Definition of done

- Notes API complete.

**Status: Implemented (2026-08-28).** Delivered via `NotesService` + `SqlAlchemyNotesRepository` on Stage 2 `notes.notes`; authenticated instrument-scoped create/list + note get/patch/delete; instrument-page private notes UI. Notes are never sent to ResearchProvider (D17 open). See `docs/engineering/STAGE-9-NOTES.md`. Recommended next implementation stage: **Stage 10 (Frontend integration)** — completed; see Stage 10 below.

---

## Stage 10 — Frontend integration

**Status: Implemented (2026-08-28).** Delivered via shared `AppShell`, home summaries, instrument chart + research polling + Evidence/notes, watchlist/portfolio integration polish, J9 error mapping, and journey smoke tests. See `docs/engineering/STAGE-10-FRONTEND-INTEGRATION.md`. Recommended next implementation stage: **Stage 11 (Security hardening)**.

### Objective

Wire Next.js App Router UI to APIs for journeys J1–J9 (v0.1 surfaces only).

### Dependencies

- Stages 3–9 (shell can start earlier)

### Files / modules expected

- `apps/web` routes: auth, home, instrument, portfolio, watchlist
- Server Components for data fetch; Client Components for chart/forms
- Disclaimer/framing chrome (D14 copy may be provisional)

### Implementation tasks

1. Auth pages and session handling.
2. Instrument page: profile, as-of quote, history chart, three research lenses, notes.
3. Portfolio page: CRUD + snapshot display (server-provided numbers only).
4. Watchlist page.
5. Explicit empty/unsupported/pending/error states.
6. No Market Context / Prediction / Decision / broker / paper-trade UI (AC-23–24).

### Tests

- Frontend critical-path tests (Playwright or equivalent) for login, add holding, open lens, unsupported ticker.
- Ensure framing visible (AC-3).

### Acceptance criteria

- J1–J9 demonstrable on fixture backend.
- AC-3, AC-8–10, AC-19 UI behaviours.

### Definition of done

- Beta-usable UI against local/staging API; no financial maths in client.

---

## Stage 11 — Security hardening

**Status: Implemented (2026-08-28).** Authn/authz, CSRF, CORS, rate limits, headers,
error/log redaction, research/Evidence tenancy, and security regression tests
hardened for private beta. See `docs/engineering/STAGE-11-SECURITY-HARDENING.md`.
Recommended next implementation stage: **Stage 12 (Testing / acceptance)**.

### Objective

Harden authz, rate limits, secret handling, CSRF, LLM egress filters, log redaction.

### Dependencies

- Stages 3–10 largely complete

### Files / modules expected

- Rate-limit middleware
- CSRF (if cookie auth)
- Redaction filters
- Security checklist doc under `docs/security/` (optional short note; do not invent legal policy)

### Implementation tasks

1. Cross-user denial matrix for all user-owned resources.
2. Rate limits on auth, search, research generate.
3. Verify no secrets in client bundle or logs.
4. LLM denylist: cost basis never; notes/holdings per D17 fallback.
5. Security review pass (human).

### Tests

- Expanded authorisation tests.
- Negative tests for rate limit and CSRF where applicable.
- Bundle scan / env leak sanity checks in CI where practical.

### Acceptance criteria

- NFR-4, NFR-5; R9 mitigations in place for beta.

### Definition of done

- Hardening checklist signed by human reviewer for private beta.

---

## Stage 12 — Testing / acceptance

**Status: Complete (2026-08-28). Verdict: CONDITIONAL ACCEPT.**
Full PRD §17 acceptance audit against the implemented product. 83 requirements
audited: 79 PASS, 4 PARTIAL (AC-3/FR-4 framing placement — blocked on D14;
NFR-13 look-ahead — unenforced source timestamps; NFR-11 accessibility), 0 FAIL,
0 BLOCKED. No P0 defects. One P1 (missing FR-18 copy) and three P2 defects were
fixed during the stage; remaining P2/P3 defects are classified and open.
J1–J9 exercised end to end, User A/B isolation complete, clean-database install
verified, all Stage 0–11 tests green, frontend production build green, no
prohibited v0.1 feature present, product-language audit clean.
See `docs/engineering/STAGE-12-ACCEPTANCE-TESTING.md`.

**Update (2026-08-28, post-decision).** The product owner closed **D14=A, D3=B,
D4=B, D7=B** (`docs/decisions/PRODUCT-OWNER-DECISIONS.md`). The D14-blocked
framing gap was then closed with the minimum change (in-shell framing banner
above main content on every screen), re-verified against the running
application, so **AC-3 and FR-4 are now PASS and all 25 acceptance criteria
PASS** — totals 81 PASS / 2 PARTIAL (NFR-11, NFR-13). Verdict stays
**CONDITIONAL ACCEPT**: NFR-13 / defect D-05 (unvalidated `source_published_at`)
must close before any real SEC-filings corpus is ingested under D7, and no
market-data vendor has been selected, so production data quality is still
unproven. **D5, D6, D8, D9, D10, D11, D12, D16, D17 and D18 remain open.**
See `docs/engineering/STAGE-12-ACCEPTANCE-TESTING.md` §18.

**Update (Stage 12.1 — Acceptance Cleanup, 2026-08-28). Status: Complete.**
A defect/remediation pass, not a product stage. **D-05 closed** — the NFR-13
look-ahead invariant `source_published_at <= captured_at` is now enforced
deterministically at the Evidence/research boundary, with defined safe behaviour
for missing, malformed, naive, timezone-differing, equal and future-dated
timestamps; no timestamp is invented and `captured_at` is never substituted for a
missing one. Real SEC ingestion remains unimplemented. **D-03 closed properly**
(the earlier fix had missed the global job queue; 8 tests still failed on a
non-empty database) and **D-12 closed**; **D-09 reduced** but still open.
Development-database verification residue removed. Acceptance re-run on a clean
database and on a deliberately populated one — **386 backend tests pass
identically in both**. **NFR-13 moves PARTIAL → PASS**; totals **82 PASS / 1
PARTIAL** (NFR-11). **No product decision was closed.** See
`docs/engineering/STAGE-12.1-ACCEPTANCE-CLEANUP.md` and
`docs/engineering/STAGE-12-ACCEPTANCE-TESTING.md` §19.

**Stage 13 (Railway deployment) has not been started.** Stage 12.1 does not
authorise it. Do not begin Quantitative Intelligence or any post-v0.1 stage.

### Objective

Full PRD §17 acceptance pass mapped to automated + scripted manual tests.

### Dependencies

- Stages 0–11

### Files / modules expected

- Consolidated test suites under `backend/tests` and `apps/web` e2e
- Acceptance traceability matrix (AC-id → test id)

### Implementation tasks

1. Fill gaps for every AC-1–AC-25.
2. Calculation, authz, Evidence, unsupported ticker, AI validation, exclusion tests all green.
3. Record known deferred product items (D3/D4/…) as test skips only with explicit reason.

### Tests

- Entire Tech Spec §23 matrix.

### Acceptance criteria

- PRD: “A build meets v0.1 only if **all** AC pass.”
- No AC-23/24/25 regressions.

### Definition of done

- Traceability matrix complete; CI required checks green on main.

---

## Stage 13 — Railway deployment

### Objective

Deploy web, api, worker, Postgres to Railway; configure secrets; cron for ingest; backup/restore note.

### Dependencies

- Stage 12
- D3/D9/D17 for production integrations (or remain on fixtures/fakes with clearly non-prod labelling)

### Files / modules expected

- `infrastructure/railway` or Railway config files
- Deploy docs in README
- Migration release step

### Implementation tasks

1. Provision services per Tech Spec §25.
2. Run migrations on deploy.
3. Set secrets in Railway only.
4. Smoke test auth + portfolio + research pending path.
5. Document restore drill before external users.

### Tests

- Post-deploy smoke checklist (manual/scripted).

### Acceptance criteria

- Private beta environment reachable over HTTPS.
- NFR-7 posture documented (best-effort).
- No excluded features exposed.

### Definition of done

- Staging/beta URL live; owner can create a user and complete J1–J9 on allowed fixtures/vendor data.

---

## Cross-cutting constraints (all stages)

1. **PRD exclusions remain exclusions** — do not “temporarily” add prediction/decision/broker UI.
2. **Import boundary:** `atlas.calculation` must not import LLM or HTTP clients (verify from Stage 7 onward).
3. **Vendor isolation:** market-data vendor changes are adapter-only.
4. **Evidence first-class:** never store provenance only in transcripts (Stage 8+).
5. **Human approval** required for architecture-altering deviations (`AGENTS.md`).

---

## Suggested near-term sequence (first two weeks of engineering)

1. Stage 0 + Stage 1  
2. Stage 2  
3. Stage 3 (with D9 decision or explicit fallback acceptance)  
4. Stage 4 with fake provider  

Product owner should close **D3, D4, D7, D9** before Stage 8 production wiring and before Stage 13 production data.

**Status (2026-08-28):** D3, D4 and D7 are closed (`docs/decisions/PRODUCT-OWNER-DECISIONS.md`). D3 freshness is **15-minute delayed** and D4 is all major-exchange US common stocks and ETFs. The vendor evaluation has been revised after Product Owner review: **Massive (Business + Full Market Delayed) is preferred but PROVISIONAL / PENDING commercial confirmation** of customer-facing display/redistribution rights with full US market coverage on a 15-minute delayed feed; **Alpaca is withdrawn as not suitable for Atlas's user-facing redistribution model** (`docs/engineering/MARKET-DATA-VENDOR-EVALUATION.md`). **No vendor is finally selected and no subscription has been purchased.**

**Correction (2026-08-28, Stage 13 pre-implementation remediation):** the sentence
previously recorded here — "D9 remains open" — was **stale**. **D9 is CLOSED:
email/password authentication with Atlas-managed sessions for v0.1.** The Product
Owner decision register (`docs/decisions/PRODUCT-OWNER-DECISIONS.md`) remains
authoritative for decision status; this line is corrected additively and earlier
changelog entries are left as historical snapshots. Production market-data wiring
is therefore gated on the Massive display-entitlement confirmation (D3 vendor
status unchanged: **preferred/provisional**), **not** on D9.

---

## Document control

Updates to stage scope that pull in PRD §8 exclusions require a new PRD version and a new implementation plan version. Engineering-only adjustments (tooling, file paths) may revise this document in place with a short changelog note at the top.
