# Atlas System Architecture v0.1

**Status:** Proposed. **Not approved.** Contains decisions that require explicit human approval (§23) and unresolved conflicts with existing documents (§25).
**Date:** 2026-08-27
**Author:** Atlas Principal System Architect (AI assistant; implementation and research assistant, not an autonomous product owner).
**Scope:** Technical architecture for the Atlas v0.1 Research Foundation, designed so the later roadmap stages (POD-11) can be added additively.
**Related:** `AGENTS.md`, `docs/product/PRD-v0.1.md`, `docs/product/PRODUCT-MANAGER-BRIEF.md`, `docs/decisions/ADR-001-initial-architecture.md`

**This document contains no application code and authorises no implementation.** Entity and interface sketches are conceptual (field name + intent), deliberately not DDL, not schema migrations, and not type definitions. Per `AGENTS.md` ("do not implement a feature until its requirements and acceptance criteria are defined") implementation may not begin until §23 is signed off and the PRD §7 decisions that gate specific modules (D3, D4, D7, D9, D10, D17, D18) are closed or explicitly deferred with a named fallback.

---

## 0. Executive summary

Atlas v0.1 is a **single-deployable modular monolith** (ADR-001 upheld) plus a **thin web client** and a **worker process sharing the same codebase**, over **one PostgreSQL database with schema-per-module isolation**, with **immutable raw vendor payloads in S3-compatible object storage**.

The five architectural commitments that everything else follows from:

| # | Commitment | Why it is load-bearing |
| --- | --- | --- |
| 1 | **Bitemporal, append-only market/fundamental/macro data.** Every fact records when it was true (`event_time` / `as_of`) and when Atlas learned it (`observed_at`). Nothing is updated in place; revisions are new rows. | This is the only way to satisfy "reproduce what Atlas knew at a historical point in time", `AGENTS.md` look-ahead and revision rules, and future backtesting. Retrofitting bitemporality later is a rewrite of every ingest path and every query. |
| 2 | **A point-in-time data access gate.** Any read used by a quantitative model, feature, prediction or backtest must pass an explicit `as_of`, and the repository layer refuses rows with `observed_at > as_of`. | Look-ahead bias becomes a mechanical, testable property instead of a discipline problem (NFR-13). |
| 3 | **A single numeric authority.** All money, weights, P&L, statistics and features are computed by tested deterministic Python functions. LLMs receive computed numbers as context and may not produce new ones; a numeric-grounding validator rejects artifacts containing numbers absent from their input bundle. | `AGENTS.md` AI principles, FR-15, AC-16, NFR-16. Enforced by architecture, not by prompt wording. |
| 4 | **Evidence is an addressable record, written by a single choke point.** All AI output flows through one gateway that records prompt version, model, input digest, retrieved sources and raw completion; artifacts without sources are never presented as sourced research. | FR-23–FR-25, PRD §20.6, and the precondition for Predictions and Decisions being able to cite anything (R12). |
| 5 | **Module boundaries are enforced in CI, not by convention.** One Postgres schema per domain module, no cross-module SQL, cross-module calls only through a published interface, checked by an import-boundary linter. | This is what makes "monolith now, extract later if a trigger fires" (§20) real rather than aspirational, and it is the cheapest insurance against the microservice pressure implied by the current repository layout (conflict C-01). |

**Deliberate non-choices for v0.1:** no Redis (§15.4), no vector database (§15.7), no time-series extension (§15.3), no message broker, no ML platform (§15.6), no LLM agent framework (§15.5), no Kubernetes. Each has a named trigger that would justify it later.

**Indicative cost:** roughly **$40–110/month** in development, **$180–520/month** in private beta, and **$1,000–4,600/month** at small-SaaS scale, with the variable component dominated by LLM tokens and market-data licensing rather than compute (§21). Market-data redistribution licensing (PRD D3) can exceed all other infrastructure combined and is the single largest cost unknown.

---

## 1. Architectural drivers

Requirements that actually shape structure. Anything not in this table is an implementation detail.

| Driver | Source | Architectural consequence |
| --- | --- | --- |
| Reproduce what Atlas knew at time T | Task; `AGENTS.md` 7, 8; NFR-13 | Bitemporal storage; append-only vendor data; effective-dated holdings; input digests on every derived artifact (§16) |
| No look-ahead bias | `AGENTS.md` 6; NFR-13 | Mandatory `as_of` on model/feature reads; embargo rules per feed; leakage tests (§17.9) |
| No survivorship bias | `AGENTS.md` backtest rules | Universe-membership history; delisted instruments retained even though unsearchable in v0.1 (§17.8, conflict C-06) |
| Deterministic numbers outside LLMs | `AGENTS.md`; FR-15; AC-16; NFR-16 | Calculation kernel as a separate module with no LLM dependency; LLM tool-calling is read-only over that kernel (§18) |
| Every claim carries provenance | POD-8; FR-23–FR-25; NFR-2 | Evidence module; AI gateway choke point; provenance surfaced in API responses (§6.3) |
| Predictions traceable to model version, inputs, timestamp; every recommendation eventually scored | `AGENTS.md` 8, 9; POD-9, POD-10 | Model registry, input-snapshot references, scheduled outcome-scoring job class reserved now (§16.9, §16.10) |
| Additive roadmap without redesign | POD-11, POD-12; NFR-15 | Sixteen domain modules defined now; future-only modules exist as boundaries and reserved schemas, not as code (§5) |
| Options and crypto later, not now | POD-6; D18; NFR-15 | Instrument class as open enumeration; venue owns the session/calendar model, including a reserved `continuous` calendar for crypto (§17.3, conflict C-07) |
| Tenant confidentiality | FR-3; NFR-5; R9 | `user_id` on every user-owned row; deny-by-default repository tenancy guard; cross-tenant denial tests (§10, §19.3) |
| Honest degradation, never a substituted number | NFR-8, NFR-9; R6 | Explicit stale/unavailable states propagated as typed API states, never fallback values (§14) |
| Cost efficiency at single-digit user counts | Task; ADR-001 rationale | Fewest possible paid dependencies; artifact caching as the main LLM cost lever; nightly batch precompute over per-request generation (§12, §21.4) |
| Beta availability only | NFR-7 | Single region, no HA, planned downtime acceptable — but backup/restore drill still mandatory (§14.6) |

---

## 2. System context

Actors and external systems. Atlas is one system boundary at this level.

```
                          ┌──────────────────────────────────┐
   Authenticated          │                                  │
   individual investor    │                                  │
   (POD-1, web browser) ──┤                                  │
                          │            A T L A S             │
   Operator / owner       │   (market intelligence and       │
   (ops, backfills,     ──┤    portfolio research platform)  │
    approvals)            │                                  │
                          │                                  │
                          └──┬────┬────┬────┬────┬────┬──────┘
                             │    │    │    │    │    │
        ┌────────────────────┘    │    │    │    │    └──────────────────┐
        │           ┌─────────────┘    │    │    └────────────┐          │
        ▼           ▼                  ▼    ▼                 ▼          ▼
 ┌────────────┐ ┌────────────┐ ┌────────────┐ ┌────────────┐ ┌────────┐ ┌──────────┐
 │ Market     │ │ Fundamental│ │ Macro data │ │ Document   │ │ LLM    │ │ Email /  │
 │ data vendor│ │ data vendor│ │ (FRED-like)│ │ corpus     │ │ provider│ │ identity │
 │  (D3)      │ │  (D3)      │ │  [future]  │ │ SEC/news   │ │ (D17)  │ │ provider │
 │            │ │            │ │            │ │  (D7)      │ │        │ │  (D9)    │
 └────────────┘ └────────────┘ └────────────┘ └────────────┘ └────────┘ └──────────┘
                                                                  │
                          ┌───────────────────────────────────────┘
                          ▼
                 ┌──────────────────────┐          ┌─────────────────────┐
                 │ Object storage       │          │ Broker  [not built] │
                 │ (raw payloads,       │          │ Final stage, POD-11 │
                 │  artifacts, models)  │          │ not committed       │
                 └──────────────────────┘          └─────────────────────┘
```

| External system | v0.1 status | Direction | Notes |
| --- | --- | --- | --- |
| Market data vendor | Required, vendor unresolved (D3) | Atlas pulls | EOD or delayed only (A7). Redistribution terms constrain caching and export (§9.2) |
| Fundamental data vendor | Required (F-03, §10 long lens) | Atlas pulls | May be the same vendor as market data |
| Macro data provider | Not in v0.1 | Atlas pulls | Module boundary reserved for Quantitative Intelligence / Market Context (D16) |
| Document corpus (SEC filings, news) | **Gated on D7** | Atlas pulls | If D7 excludes documents, the retrieval layer degenerates to structured-data retrieval and no vector search ships (§15.7, challenge CH-06) |
| LLM provider | Required for F-10 | Atlas pushes prompts, pulls completions | Zero-retention / no-training terms are a hard requirement (§19.7) |
| Email / identity provider | Required for F-01 | Atlas pushes | Shape depends on D9 (§10.1) |
| Object storage | Required | Read/write | Immutable raw payload preservation (`AGENTS.md` 7) |
| Broker | Not built, not committed | — | Boundary reserved only; no credentials, no code, no UI (§22.3) |

---

## 3. Container architecture

Four runtime containers plus two managed data stores. All Atlas containers are built from **one repository and one Python application package**; the web client is a separate build artifact.

```
                      Internet (TLS only, HSTS)
                               │
                    ┌──────────┴───────────┐
                    │  Edge / CDN (static) │
                    └──────────┬───────────┘
                               │
        ┌──────────────────────┴──────────────────────┐
        │                                             │
        ▼                                             ▼
┌───────────────────────┐                  ┌──────────────────────────────┐
│ C1  Web client        │   HTTPS / JSON   │ C2  Atlas API                │
│ Next.js (TS)          │─────────────────▶│ Python + FastAPI             │
│ - rendering only      │   session cookie │ - HTTP boundary              │
│ - zero financial      │◀─────────────────│ - authn/authz                │
│   logic               │                  │ - domain modules (§4)        │
│ - no vendor keys      │                  │ - deterministic calc kernel  │
└───────────────────────┘                  │ - enqueues jobs              │
                                           └───────┬──────────────┬───────┘
                                                   │              │
                        same codebase, different    │              │
                        entrypoint ─────────────────┤              │
                                                    ▼              │
                                     ┌──────────────────────────┐  │
                                     │ C3  Worker               │  │
                                     │ - ingestion jobs         │  │
                                     │ - AI research jobs       │  │
                                     │ - derived recompute      │  │
                                     │ - [future] ML train/infer│  │
                                     │ - [future] outcome scorer│  │
                                     └──────┬──────────┬────────┘  │
                                            │          │           │
                                     ┌──────┘          └───────┐   │
                                     ▼                         ▼   ▼
                     ┌────────────────────────────┐   ┌──────────────────────┐
                     │ C5  PostgreSQL             │   │ C6  Object storage   │
                     │ - schema per module        │   │ - raw payloads       │
                     │ - bitemporal fact tables   │   │ - AI completions     │
                     │ - job queue (SKIP LOCKED)  │   │ - model artifacts    │
                     │ - audit log                │   │ - exports            │
                     └────────────────────────────┘   └──────────────────────┘

                     ┌────────────────────────────┐
                     │ C4  Scheduler (cron)       │  triggers job enqueue only;
                     │ - market-calendar aware    │  holds no business logic
                     └────────────────────────────┘
```

| Container | Technology (§15) | Responsibility | Scaling unit | State |
| --- | --- | --- | --- | --- |
| C1 Web client | Next.js + TypeScript | Presentation, session handling, charts, provenance UI, guardrail-safe rendering | Stateless, CDN-cacheable | None beyond session cookie |
| C2 Atlas API | Python 3.12 + FastAPI | HTTP boundary, authn/authz, orchestration, deterministic calculations, read models | Horizontal replicas (stage 2+) | Stateless |
| C3 Worker | Same package, worker entrypoint | All long-running and scheduled work; the only container that talks to vendors and the LLM provider | Horizontal, later split by queue class | Stateless; checkpoints in Postgres |
| C4 Scheduler | Platform cron | Enqueues jobs on a market-calendar-aware timetable | Single instance | None |
| C5 PostgreSQL | Managed Postgres 16 | System of record, job queue, audit log | Vertical, then read replica | Durable |
| C6 Object storage | S3-compatible (R2) | Immutable raw payloads, large artifacts, model binaries | Managed | Durable, versioned |

**Why the worker is the only egress point.** Vendor and LLM credentials exist in exactly one container; the API never blocks on a third-party call; vendor rate limits are enforced in one place; and a vendor or LLM outage degrades a background pane instead of an HTTP request (§14.2). This also resolves the latency conflict C-08: research generation is asynchronous by construction.

**Why the web client is a separate container but a thin one.** It carries no financial logic and no vendor credentials, so if the second deployable proves not worth its cost in beta, it can be replaced by server-rendered templates without touching a domain module (challenge CH-07, AD-03).

---

## 4. Component architecture inside the monolith

Two orthogonal decompositions are in play, and conflating them is the main documentation conflict with ADR-001 (C-02). This document uses:

- **Technical layers** — how a request is processed (this section).
- **Domain modules** — what business capability owns which data (§5).

ADR-001's list ("Web application, API, Background workers, Quantitative engine, ML engine, Research/AI engine") is a *container and layer* list, not a domain list. Both are needed; they are not the same axis.

```
┌───────────────────────────────────────────────────────────────────────────┐
│ L1  Interface layer            HTTP routes, request/response schemas,     │
│                                session, CSRF, rate limits, error mapping. │
│                                No business rules. No SQL.                 │
├───────────────────────────────────────────────────────────────────────────┤
│ L2  Application layer          Use cases / orchestration per journey      │
│                                (J1–J9). Transaction boundaries. Calls     │
│                                domain modules through their published     │
│                                interfaces only.                           │
├───────────────────────────────────────────────────────────────────────────┤
│ L3  Domain modules (§5)         identity │ instruments │ marketdata │      │
│                                fundamentals │ portfolio │ watchlists │    │
│                                research │ evidence │ … (16 total)         │
│                                Each owns its schema; exposes an interface;│
│                                never reads another module's tables.       │
├───────────────────────────────────────────────────────────────────────────┤
│ L4  Calculation kernel          Pure deterministic functions: valuation,   │
│     (no I/O, no LLM, no clock)  weights, P&L vs cost, concentration,       │
│                                adjustment factors, trading-day arithmetic. │
│                                Property-tested. The numeric authority.     │
├───────────────────────────────────────────────────────────────────────────┤
│ L5  Ports / adapters            Vendor clients, LLM gateway, object store, │
│                                email, clock, job queue. One adapter per    │
│                                external concern; all mockable.            │
├───────────────────────────────────────────────────────────────────────────┤
│ L6  Platform                    Config, secrets access, logging, tracing,  │
│                                metrics, migrations, tenancy guard,         │
│                                point-in-time read gate.                    │
└───────────────────────────────────────────────────────────────────────────┘
```

### 4.1 Dependency rules (CI-enforced)

| Rule | Enforcement |
| --- | --- |
| L1 → L2 → L3 → L4; L3/L4 may use L5 ports; nothing imports L1 or L2 downward | Import-boundary linter contract in CI |
| A domain module may import another module's **interface package only**, never its internals or its tables | Import-boundary linter + one Postgres schema per module |
| L4 calculation kernel imports nothing outside itself and the shared types package | Import-boundary linter; unit tests run with network and clock disabled |
| No module imports the LLM gateway except `research` | Import-boundary linter. This is the structural form of `AGENTS.md` "keep deterministic calculations outside LLMs" |
| The shared kernel is types only: money, quantity, instrument identity, horizon, as-of, session date, currency | Package with no dependencies; reviewed additions |
| Cross-module reads that need joins go through a published read-model interface, not SQL joins across schemas | Code review + schema grants when the SaaS stage arrives (§19.3) |

**Why this matters more than it looks.** A modular monolith without mechanical boundary enforcement becomes a distributed monolith the moment it is split. These rules are the extraction seams named in §20.3; they cost almost nothing now and are the entire justification for declining microservices.

### 4.2 Concurrency and transaction model

- The API is async (ASGI); database access uses a connection pool sized well below Postgres `max_connections`, with a pooler introduced at stage 2.
- One transaction per use case; jobs are enqueued **inside** the same transaction as the domain write (transactional outbox semantics, free because the queue is a Postgres table — §15.4). No "wrote the holding, lost the recompute" class of bug.
- All jobs are idempotent and keyed by a natural idempotency key (feed + session date + instrument, or artifact input digest), so retries and overlapping schedules cannot double-write facts.
- Long-running work never happens in an HTTP request. Hard request timeout; the calculation kernel is fast enough (a ≤50-holding book, NFR-10) to run inline.

---

## 5. Domain boundaries

Sixteen domains. **v0.1 implements six-and-a-half.** The remainder exist in this document as boundaries, reserved schema names and interface intents — no tables, no code, no UI. Reserving a name costs nothing; discovering later that Evidence cannot be cited costs a rewrite (R12).

| # | Domain | v0.1 status | Owns | Must never own |
| --- | --- | --- | --- | --- |
| 1 | **Identity** | **Implemented** | User account, credentials/external subject reference, session, consent flags (D17), tenancy anchor | Portfolio data, research |
| 2 | **Instruments** | **Implemented** (equity, ETF only) | Canonical instrument identity, class (open set), venue/exchange, symbol history, universe membership history, listing/delisting dates | Prices, fundamentals |
| 3 | **Market data** | **Implemented** (EOD/delayed) | Raw vendor payload references, normalised bars/quotes, corporate actions, adjustment factors, session metadata, feed freshness | Portfolio maths, research text |
| 4 | **Fundamentals** | **Implemented** (thin: profile + basic facts) | Reported financial facts with period, filing date and restatement lineage; issuer/ETF descriptive data | Valuation opinions |
| 5 | **Macro data** | Future-ready only | Macro series with reference period, release date and vintage | — |
| 6 | **Portfolio** | **Implemented** (one long-only USD book) | Portfolio, effective-dated holdings, optional average cost, optional acquired date, holding change history | Prices, recommendations, orders |
| 7 | **Watchlists** | **Implemented** | Watchlist membership | — |
| 8 | **Research** | **Implemented** (narrow, sourced) | Research request/artifact lifecycle, horizon lenses, prompt versions, retrieval bundles, private user notes | Numbers of its own; Predictions; Decisions |
| 9 | **Evidence** | **Implemented** (first-class) | Evidence records: source, locator, excerpt, as-of, optional instrument, optional horizon, integrity hash, citation edges | Interpretation; outcomes (PRD §20.3 rule 6) |
| 10 | **Quantitative intelligence** | Future-ready only | Deterministic analytics, indicators, factor values, **Market Context** as-of snapshots (D16) | Forecasts of any kind (PRD §20.5) |
| 11 | **Machine learning** | Future-ready only | Feature definitions, feature values with as-of, datasets, training runs, model registry, model cards | Serving user-facing text |
| 12 | **Predictions** | Future-ready only | Prediction objects: target, horizon, model version, input snapshot reference, uncertainty, issued-at, scheduled scoring | Decision fields |
| 13 | **Decisions** | Future-ready only | Decision objects with the POD-10 field set and citation edges to Evidence/Prediction/Context | Being generated as free text |
| 14 | **Risk** | **Implemented (thin)** | Concentration statistics from current weights (F-08); data-completeness signals | VaR, factor risk, stress tests in v0.1 |
| 15 | **Paper trading** | Future-ready only | Simulated cash ledger, orders, fills, simulated positions | Live orders; research panes as tickets |
| 16 | **Broker integration** | Future-ready only, not committed | Broker connection, credential custody, order routing, reconciliation | Anything in v0.1, including credential fields |

### 5.1 Allowed dependency directions

Modules are layered by what they are allowed to depend on. A module may depend only on modules in a **lower** tier, plus `identity` for tenancy. The authoritative, pairwise version of this rule is Appendix A; the tiers below are the shape it enforces.

```
 Tier 6   papertrading*   broker*
          Consume typed Decisions or explicit user orders. Never LLM text.
             ▲
 Tier 5   decisions*
          Cites evidence (mandatory), may cite predictions* and quant* context.
             ▲
 Tier 4   predictions*
          Consumes ml*, quant*, evidence. Never consumes decisions*.
             ▲
 Tier 3   research  (consumer-only: nothing depends on it)        ml*
          research reads instruments, marketdata, fundamentals,   ml* reads
          quant*, evidence — and produces artifacts + evidence.   quant* + facts.
             ▲
 Tier 2   quant*                                risk
          Reads marketdata, fundamentals,        Reads portfolio + marketdata.
          macro*, evidence.                     Thin in v0.1.
             ▲
 Tier 1   marketdata   fundamentals   macro*   portfolio   watchlists   evidence
          All read instruments; macro* reads nothing. portfolio does NOT read
          marketdata (invariant 4).
             ▲
 Tier 0   identity        instruments
          identity is read by every user-scoped module, for tenancy only.
```

`*` future-ready only.

Invariants derived from this graph:

1. **Nothing depends on `research`.** Research consumes; it never becomes an input to deterministic maths. If a future module needs a research output, it consumes the **Evidence** it produced, not the prose.
2. **`evidence` depends on nothing but `instruments`.** It must remain citable by every later object (PRD §20.3).
3. **`predictions` may not depend on `decisions`**, and `decisions` may cite `predictions` (PRD §20.3 rule 2/3).
4. **`portfolio` never depends on `marketdata`.** Valuation is an application-layer join of a portfolio read model and a market-data read model through the calculation kernel, so the book still loads when quotes are unavailable (NFR-9).
5. **`papertrading` and `broker` sit downstream of `decisions`** and consume typed objects or explicit user orders, never LLM text (PRD §20.3 rule 7).

### 5.2 What "future-ready only" means concretely

For a future-only domain, v0.1 ships: a reserved schema name, a documented boundary in this file, and the extension points its later existence requires (a citation-capable Evidence id, a shared horizon vocabulary, a model-version reference type, an outcome-scheduling job class). It does **not** ship tables, endpoints, feature flags, dead code or hidden UI. PRD §8 and AC-23/24/25 forbid partial smuggling; a reserved name is not a partial feature.

---

## 6. Data flows

### 6.1 Reference and market data ingestion (nightly, worker)

```
 scheduler (market-calendar aware)
        │  enqueue ingest_run(feed, session_date)
        ▼
   worker: vendor adapter ── HTTP ─▶ vendor
        │  1. receive payload
        ▼
   object storage: raw/{vendor}/{feed}/{ingest_date}/{sha256}.json.gz     ← WRITE RAW FIRST
        │  2. record raw_payload row (hash, uri, request params, received_at)
        ▼
   normalise (pure function, vendor-specific → canonical model)
        │  3. validate: schema, ranges, session validity, symbol resolution
        ▼
   append bitemporal facts (bars, corporate actions, fundamental facts)
        │  observed_at = ingest instant; event_time/as_of = vendor's own dating
        │  no UPDATE; a revised value is a new row (§17.6)
        ▼
   update feed_freshness watermark + ingest_run outcome (rows in / rejected / anomalies)
        │
        ├─▶ enqueue derived recompute (adjustment factors, session aggregates)
        └─▶ emit metrics: rows, lag, rejects, vendor latency, cost units
```

Rules: raw is written to object storage **before** normalisation, so a normaliser bug never loses the vendor's truth (`AGENTS.md` 7). Normalisation is a pure function of (raw payload, vendor mapping version) so it can be replayed from raw at any time — replay is the recovery path for every ingest defect. Rejected records are quarantined with a reason, never silently dropped.

### 6.2 Portfolio valuation (read path, no vendor call)

```
 API request: GET portfolio snapshot (authenticated user)
        │
        ├─▶ portfolio module: effective holdings as of now (or requested as_of)
        ├─▶ marketdata module: latest bar per instrument with as_of ≤ requested as_of
        │        (returns value + as_of + staleness state, or explicit no-price state)
        ▼
   calculation kernel (L4, pure):
        market_value, weights over the priced subset, P&L vs user cost, concentration
        Decimal arithmetic; unpriced holdings excluded from the denominator with a reason
        ▼
   response: per-holding rows + snapshot totals + per-figure as_of + explicit
             data-completeness notices  (FR-16, FR-17, AC-13, AC-14)
```

No LLM is on this path. No vendor is on this path. This is the structural guarantee behind AC-16.

### 6.3 Sourced research generation (asynchronous, worker)

```
 user opens instrument lens (short | medium | long)
        │
        ▼
 research module: is there a valid artifact for
   (instrument, horizon, prompt_version, model_id, input_digest)?
        │
        ├── yes ─▶ serve cached artifact + Evidence provenance      (cost lever, §12.4)
        │
        └── no ─▶ enqueue research_job; UI shows an explicit pending state (C-08)
                     │
                     ▼
       ┌─────────────────────────────────────────────────────────────────┐
       │ 1. RETRIEVAL (deterministic)                                    │
       │    structured facts (instruments, marketdata, fundamentals)     │
       │    + document excerpts if D7 allows, each with source locator   │
       │    + computed numbers from the calculation kernel               │
       │    → typed context bundle, every element carrying source + as_of│
       │    → bundle digest (sha256) recorded                            │
       ├─────────────────────────────────────────────────────────────────┤
       │ 2. EGRESS FILTER (§19.7)                                        │
       │    classification check; redaction; never cost basis;           │
       │    holdings only under consent; record what left the perimeter  │
       ├─────────────────────────────────────────────────────────────────┤
       │ 3. LLM CALL (schema-constrained output, read-only tools only)   │
       │    raw completion → object storage; tokens + cost recorded      │
       ├─────────────────────────────────────────────────────────────────┤
       │ 4. VALIDATION (rejects, does not repair)                        │
       │    a. every claim maps to ≥1 bundle source        → else reject │
       │    b. every number appears in the bundle (tolerance) → reject   │
       │    c. no directive / certainty language           → reject      │
       │    d. schema + horizon consistency                → reject      │
       ├─────────────────────────────────────────────────────────────────┤
       │ 5. PERSIST                                                      │
       │    artifact (status: valid | rejected | insufficient_sources)   │
       │    + Evidence records for each sourced claim (FR-23)            │
       │    Rejected and insufficient artifacts are stored for audit and │
       │    never rendered as sourced research (FR-25, AC-21)            │
       └─────────────────────────────────────────────────────────────────┘
```

Validation **rejects rather than repairs**. A repaired artifact is an artifact whose provenance is a fiction.

### 6.4 Future flows (boundaries only)

| Flow | Stage | Where it attaches without redesign |
| --- | --- | --- |
| Market Context snapshot | Quantitative Intelligence | New `quant` job class writing as-of snapshot rows; cited by Evidence and later objects |
| Feature computation | Predictive Intelligence | `ml` module reading exclusively through the point-in-time gate (§16.5) |
| Prediction issuance + scheduled scoring | Predictive Intelligence | `predictions` module + the reserved outcome-scoring job class (§16.10) |
| Decision drafting | AI Decision Support | `research`/AI layer produces a **draft**; deterministic sizing and risk fields are computed in L4; validation and human approval gate emission (§18.5) |
| Paper fill | Paper Trading | `papertrading` consumes a Decision or an explicit user order; its own cash ledger; reuses corporate-action data already stored |

---

## 7. Request flows

Synchronous flows, mapped to PRD journeys. Every response carries the as-of of each figure; there is no "current" without an as-of (R6).

| Journey | Path | Latency budget | Degradation |
| --- | --- | --- | --- |
| J1 Enter safely | Web → API session create → identity module → framing served with app shell | < 1 s | Auth provider down → explicit sign-in error; no anonymous fallback |
| J2 Identify instrument | Web → API search → `instruments` read model (Postgres, in-process cached universe) → profile + latest bar from `marketdata` | < 1 s search, < 2 s profile | No price → typed `no_quote` state; out of universe → typed `unsupported` state (FR-8, AC-7) |
| J3 Watchlist | Web → API → `watchlists` (+ instrument existence check) | < 500 ms | None; local durable data only |
| J4 Record the book | Web → API → `portfolio` write in one transaction + audit log + enqueue snapshot invalidation | < 500 ms | Vendor state irrelevant; the book is Atlas-owned |
| J5 Honest snapshot | §6.2 | < 2 s for ≤ 50 holdings (NFR-10) | Missing prices produce labelled exclusions, never zeros (AC-14) |
| J6 Horizon research | Web → API → `research` artifact lookup; miss → pending state + background job (§6.3) | < 1 s for cached; generation seconds to minutes, asynchronous | LLM down → per-lens error state; structured lens content still renders (NFR-9) |
| J7 Trace a claim | Web → API → `evidence` provenance for an artifact: generated-at, prompt/model version, source list | < 1 s | If sources are absent, the artifact was never presented as sourced (AC-21) |
| J8 Thesis note | Web → API → `research` notes (user-scoped, never in a prompt without explicit action) | < 500 ms | — |
| J9 Missing data | Any read returning a typed `unsupported` / `no_data` / `stale` state | — | The whole point: the state is a first-class response shape, not an empty string |

**Read-model discipline.** Journey endpoints return purpose-built read models (per-figure as-of, completeness notices, provenance handles), not raw entities. This keeps the web client free of financial logic and keeps AC-13/AC-14/AC-20 testable at the API layer rather than through the DOM.

---

## 8. Background processing

### 8.1 Job classes

| Class | Trigger | Priority | Idempotency key | Notes |
| --- | --- | --- | --- | --- |
| `ingest.market_eod` | Scheduler, after session close + vendor publish lag | High | feed + session_date (+ instrument batch) | Market-calendar aware; skipped on holidays; half-day aware (§17.3) |
| `ingest.corporate_actions` | Scheduler, daily | High | feed + effective_date | Ingested in v0.1 even though not auto-applied to holdings (conflict C-05) |
| `ingest.fundamentals` | Scheduler, daily/weekly | Medium | feed + issuer + period + filing revision | Revisions append; never overwrite (§17.6) |
| `ingest.reference` | Scheduler, daily | Medium | feed + snapshot date | Universe membership, listing/delisting, symbol changes (§17.8) |
| `derive.adjustments` | After corporate-action ingest | Medium | instrument + adjustment version | Recomputes cumulative factors; unadjusted rows untouched (§17.5) |
| `research.generate` | User demand (cache miss) or nightly warm-up for watchlist/holdings | Low, per-user fair-share | instrument + horizon + prompt_version + model_id + input_digest | The dominant variable cost; budget-capped (§21.4) |
| `maintenance.*` | Scheduler | Low | run date | Retention/lifecycle, freshness audit, backup verification, cost rollup |
| `ml.*`, `quant.*`, `outcome.score` | Future | — | — | Reserved class names; the outcome scorer is the mechanism behind `AGENTS.md` 9 |

### 8.2 Execution guarantees

- **At-least-once with idempotent handlers.** Exactly-once is not achievable and not needed; idempotency keys and append-only facts make duplicates harmless.
- **Transactional enqueue** with the originating domain write (§4.2).
- **Bounded retries** with exponential backoff and jitter; classified errors (retryable vendor 429/5xx vs permanent 4xx/validation) decide retry vs dead-letter.
- **Dead-letter queue** with a reason, the payload reference and an operator replay path; DLQ depth is an alerting metric.
- **Watermarks, not "since last run".** Every feed keeps a durable watermark so a missed night is detected and backfilled explicitly rather than silently skipped (R6).
- **Concurrency limits per vendor** to respect rate limits and per-user fair-share limits on research jobs so one user cannot starve the queue or the token budget.
- **No job may write outside its module's schema**, so the boundary rules hold in the worker as well as the API.

---

## 9. External integrations

### 9.1 Adapter pattern (one per external concern)

Each integration is an adapter behind a narrow port: `MarketDataSource`, `FundamentalsSource`, `MacroSource` (future), `DocumentSource` (D7-gated), `LlmGateway`, `ObjectStore`, `Mailer`, `Clock`, `JobQueue`. Adapters translate vendor shapes into the canonical model and are the **only** place vendor vocabulary exists. Rationale: PRD D3 is unresolved, so vendor lock-in at the domain layer would be a self-inflicted wound; and adapter swapping is a direct cost lever (§21.4). Counterweight to `AGENTS.md` "avoid premature abstractions": exactly one port per external concern, no plugin registry, no generic "provider framework", and no second implementation written speculatively.

### 9.2 Integration policies

| Concern | Policy |
| --- | --- |
| Credentials | Environment-injected, worker-only, never in the web bundle or the API container's egress path (§19.4) |
| Rate limits | Per-vendor concurrency and token-bucket limits in the worker; 429 respected with backoff; quotas tracked as metrics |
| Caching vs licensing | Vendor terms constrain retention and redistribution. Atlas caches for internal use; **any user-facing export or third-party sharing of vendor data is gated on the D3 contract** and is out of scope until reviewed |
| Payload preservation | Raw payloads immutable and content-addressed; a vendor's own correction arrives as a new payload plus new fact rows |
| Contract drift | Adapter schema contract tests run against recorded fixtures in CI and against a small live smoke check on a schedule; drift raises an alert rather than corrupting facts |
| Symbol resolution | Vendor symbols are mapped to Atlas instrument ids at ingest; unresolved symbols are quarantined, never guessed (R2, AC-7) |
| LLM provider | Zero-retention / no-training terms mandatory; model id and parameters recorded per artifact; provider swap must not change stored artifact semantics (§18.6) |
| Broker | No integration, no credential storage, no sandbox keys in v0.1 (§22.3) |

---

## 10. Authentication and authorisation

### 10.1 Authentication

Shape is gated on **D9**. The architecture pre-commits only to properties, not to a provider:

- Server-side sessions in an httpOnly, Secure, SameSite=Lax cookie. **Not** a JWT in browser storage: sessions are revocable, XSS-exfiltration-resistant, and simpler to reason about for a book of confidential holdings.
- Credentials, if Atlas holds them, use a memory-hard slow hash (Argon2id) and are never recoverable as plaintext (NFR-4). If a hosted identity provider is chosen, Atlas stores only an external subject reference plus email.
- The `identity` module owns the user record and is keyed by an internal user id, so a provider change is a migration inside one module and not a rewrite of every foreign key (this is the reason D9 does not block the rest of the design).
- Recommended default for private beta: **email magic link** (no password to leak, minimal PII) with a hosted-IdP option if beta operations demand SSO. See AD-09.

### 10.2 Authorisation

- **Deny by default.** Every user-scoped read and write passes through a tenancy guard in the repository layer that requires an explicit principal; a query without a principal raises rather than returning rows. Absence of a filter is a crash, not a leak (FR-3, NFR-5).
- **Resource ownership checks server-side only.** The web client's state is never trusted (AGENTS.md security rules).
- Reference data (instruments, bars, corporate actions, fundamentals) is global read-only and needs no tenancy filter — it is separated by schema so the distinction is structural rather than remembered.
- Roles in v0.1: `user` and `operator`. Operator actions (backfill, replay, model promotion, universe change) are audit-logged with an actor and require authentication through the same identity system — no shared admin key.
- Approval gates as authorisation: future Decision emission and model promotion require an explicit operator action recorded in the audit log (`AGENTS.md` human-approval rule).
- Row-level security in Postgres is **deferred** (AD-13): the repository guard plus cross-tenant denial tests is the v0.1 control; RLS becomes worthwhile as defence-in-depth when multiple engineers and multiple write paths exist.

---

## 11. Storage architecture

### 11.1 Why one PostgreSQL database

Volumes are small. An EOD-only universe of ~6,000 instruments over 20 years is on the order of 30M bar rows — comfortable for a single well-indexed, range-partitioned Postgres instance for years. One database also gives transactional enqueue, cross-domain consistency, and one backup/restore story. Splitting storage per module now would buy isolation nobody needs and lose the consistency everybody needs.

### 11.2 Schema-per-module

| Schema | Contents (conceptual) |
| --- | --- |
| `identity` | users, sessions, consents |
| `instruments` | instrument, instrument_class (open set), venue, symbol_history, universe_membership (effective-dated), listing_status |
| `marketdata` | raw_payload_ref, bar (partitioned by session month), quote_snapshot, corporate_action, adjustment_factor, feed_freshness, ingest_run, quarantine |
| `fundamentals` | fundamental_fact (period_end, filing_date, revision), issuer_profile, fund_profile |
| `portfolio` | portfolio, holding (effective-dated), holding_change |
| `watchlists` | watchlist, watchlist_item |
| `research` | research_request, research_artifact, prompt_version, retrieval_bundle, note |
| `evidence` | evidence, evidence_source, citation (polymorphic subject: artifact today; prediction/decision later) |
| `audit` | audit_log (append-only), operator_action |
| `jobs` | job, job_attempt, dead_letter, watermark |
| `macro`, `quant`, `ml`, `predictions`, `decisions`, `papertrading`, `broker` | **Reserved. Empty in v0.1.** |

Reserved-but-empty schemas are documentation with teeth: they make it obvious when a module starts writing outside its boundary, and they are the grant boundary when per-module database roles are introduced at the SaaS stage.

### 11.3 Storage conventions

| Convention | Rule | Reason |
| --- | --- | --- |
| Money and quantity | Exact decimal (`NUMERIC`), never binary floating point; currency stored explicitly even though v0.1 is USD-only (POD-2) | Rounding errors in P&L are correctness defects (NFR-1); multi-currency is a later reality |
| Statistics and features | float64 is acceptable; the calculation kernel documents which functions are decimal-exact and which are floating point | Honest precision boundaries |
| Time | UTC instants (`timestamptz`) plus, where relevant, an exchange-local `session_date`; naive timestamps forbidden | §17.1 |
| Identity | Internal surrogate ids; vendor identifiers are attributes, never primary keys | Vendor changes must not break references (D3/D18) |
| Mutability | Vendor-sourced facts append-only; user-owned rows mutable but change-logged and effective-dated | Point-in-time reconstruction (§16.11) |
| Partitioning | Range-partition high-volume time series by month at creation time | Cheap now, painful later |
| Deletes | User data deletion is honoured; vendor facts are never deleted by user action; retention runs as an explicit maintenance job with pinning (§11.5) | Privacy vs auditability, resolved explicitly |

### 11.4 Object storage layout

```
raw/{vendor}/{feed}/{ingest_date}/{sha256}.json.gz     immutable vendor payloads
ai/completions/{artifact_id}.json                      raw LLM completion + params
ai/bundles/{bundle_digest}.json                        retrieval bundle as sent (post-redaction)
models/{model_id}/{version}/…                    [future] model binaries + model card
datasets/{dataset_id}/{version}/…                [future] point-in-time training snapshots
exports/{user_id}/{export_id}/…                        user data export (privacy right)
```

Content-addressed keys where the content defines identity (raw payloads, bundles); bucket versioning on; lifecycle transitions to infrequent-access tiers rather than deletion; server-side encryption; no public objects; access via the `ObjectStore` port only.

### 11.5 Retention and pinning

Gated on **D10**, but one architectural rule is not negotiable: **anything referenced by an Evidence, Prediction or Decision record is pinned and exempt from expiry.** A rolling retention window that deletes the inputs of a stored prediction destroys the traceability `AGENTS.md` 8 requires — see conflict C-09. The maintenance job must refuse to expire a pinned object and must alert if asked to.

### 11.6 Backup and recovery

Daily managed snapshots plus point-in-time recovery where the platform offers it; object storage versioning as its own recovery path; **a restore drill executed and documented before the first external beta user is admitted.** Untested backups are not backups, and NFR-7's low availability bar does not extend to data loss.

---

## 12. Caching

Six layers, each with an explicit invalidation story. Everything here is a cost and latency optimisation; **no cache is allowed to change a displayed number's meaning or as-of.**

| Layer | Contents | Key | Invalidation | Notes |
| --- | --- | --- | --- | --- |
| 1 CDN / browser | Static assets, fonts, JS | Build hash | Immutable, hashed | Never user data |
| 2 In-process LRU | Instrument metadata, exchange calendars, prompt versions, config | Entity id + version | Short TTL + version bump | Removes the hottest reads without any infrastructure |
| 3 Read-model cache | Public instrument page projections | instrument + session_date + data_version | Event-driven on ingest completion | Safe to share across users because it is public data |
| 4 User-scoped snapshot cache | Portfolio snapshot | user + as_of + holdings_version + price_version | Invalidated on holding mutation or new prices | **Never** keyed without the user; cross-tenant cache keys are a security defect (§19.3) |
| 5 AI artifact store | Research artifacts | instrument + horizon + prompt_version + model_id + input_digest | Superseded when inputs or prompt version change | This is the artifact table itself, not a cache tier — the single largest LLM cost lever (§21.4) |
| 6 Vendor response cache | Recent vendor payloads | Request fingerprint | TTL bounded by vendor terms | Protects quotas during retries and backfills |

Rules: cache keys always include the data version or as-of, so staleness is visible rather than hidden; negative caching for unknown symbols uses a short TTL so a universe update is not masked; no PII or secrets in any cache; caches are optional by construction, so a cache outage degrades latency only (§14.2). Layers 2–6 need no Redis in v0.1 (§15.4).

---

## 13. Observability

| Signal | Contents | Purpose |
| --- | --- | --- |
| Structured logs (JSON) | request id, job id, module, user reference (pseudonymous), outcome; **redaction filter applied** | Debugging without leaking holdings, notes or secrets (`AGENTS.md`: never expose secrets in logs) |
| Traces (OpenTelemetry) | HTTP request spans, job spans, vendor and LLM call spans with token counts | Latency attribution across the async research path |
| Technical metrics | Request rate/errors/duration, DB pool saturation, job queue depth and oldest-age, DLQ depth, cache hit rate | Operational health and the stage-2 scaling triggers (§20.2) |
| **Domain metrics** | Feed freshness lag vs expected publication per feed; ingest rows/rejects/quarantine; adjustment recompute counts; artifact validation rejection rate by reason; numeric-grounding failures; evidence coverage (sourced artifacts ÷ artifacts shown); unsupported-symbol rate; LLM tokens and cost per artifact and per user | These, not CPU graphs, are how Atlas detects that it is being *wrong* rather than merely slow |
| Audit log | Separate append-only store (§19.8) | Compliance and forensics; not mixed with debug logs |
| Error tracking | Exceptions with release version, scrubbed context | Triage |

Alert on: freshness miss for a feed after the market-calendar-expected publication window, ingest reject ratio above threshold, DLQ non-empty, validation rejection-rate spike, LLM daily spend above budget, auth anomaly (failed-login or magic-link burst), backup verification failure, numeric-grounding failure (treated as a **severity-1 correctness defect**, not a warning).

**Cost stance:** free tiers of a hosted error tracker and a hosted metrics/dashboard service at dev and beta; self-hosting a metrics stack is more expensive in attention than money (§21).

---

## 14. Failure and degradation behaviour

Degradation principle, in priority order: **(1) never present a wrong or fabricated number; (2) never present stale data as fresh; (3) prefer a typed unavailable state over a guess; (4) keep Atlas-owned data readable when third parties fail.**

### 14.1 Dependency failure matrix

| Failure | System behaviour | User-visible state | Requirement |
| --- | --- | --- | --- |
| Market data vendor down / rate-limited | Retry with backoff; circuit breaker opens; watermark unadvanced; alert | Last known price **with its as-of** plus an explicit stale badge; snapshot labelled as valued at that as-of | NFR-8, R6 |
| Vendor returns corrupt or out-of-range data | Validation quarantines the batch; facts unchanged; alert | Previous good data with as-of | `AGENTS.md` 7 |
| Vendor silently revises history | New fact rows with a new `observed_at`; prior vintage retained | Charts reflect latest vintage; historical reconstruction still possible | §17.6 |
| LLM provider down / over budget | Research job fails with a typed reason; no partial artifact persisted as valid | Per-lens error or pending state; structured lens content and the book still render | NFR-9, AC-21 |
| LLM output fails validation | Artifact stored as `rejected` with reason; not rendered | "Cannot support this from available sources" | FR-25 |
| Object storage unavailable | Ingest halts **before** normalisation (raw-first rule); jobs retry; no facts written | Existing data unaffected | `AGENTS.md` 7 |
| Postgres unavailable | API returns 503 with a maintenance state; workers back off | Honest outage page | NFR-7 permits it |
| Worker backlog | Priority shedding: research jobs shed before ingest jobs; per-user fair-share preserved | Research panes pending; prices current | Ingest correctness outranks research freshness |
| Poison job | Bounded retries → DLQ with reason and payload reference | Nothing | §8.2 |
| Web client build/CDN failure | API unaffected | Client error page | Presentation-only tier |
| Cache layer failure | Recompute path | Slower, identical numbers | §12 |
| Clock/scheduler skew | Market-calendar-aware jobs are idempotent and watermark-driven | Nothing | §17.3 |

### 14.2 Resilience mechanisms

Timeouts on every external call; bounded retries with jitter; circuit breakers per vendor; bulkheads via separate queue classes so a research-token exhaustion cannot delay EOD ingestion; graceful shutdown that returns in-flight jobs to the queue; health endpoints distinguishing liveness from dependency readiness; a maintenance mode that keeps read paths alive where possible.

### 14.3 What is explicitly *not* built in v0.1

Multi-region failover, hot standby, automatic vendor failover to a second data provider, queue-level priority preemption beyond class shedding. Each is justified only by an availability commitment Atlas has not made (NFR-7).

---

## 15. Technology decisions

Each decision states the choice, the reasoning, the cost implication, what was rejected and the trigger that would reopen it. Popularity is not a reason; several popular choices are declined below.

### 15.1 Frontend

**Choice:** Next.js (React) with TypeScript, strict mode; server-side rendering for the app shell; a lightweight charting library (uPlot or Lightweight Charts) rather than a heavyweight suite; **no financial logic in the client**.

**Reasoning:** The v0.1 UI is mostly server-shaped data with one genuinely interactive element (the price chart) and one asynchronous element (the research pane). SSR keeps as-of labels and disclaimer chrome server-controlled, which matters because AC-Framing treats missing framing as a defect. TypeScript gives the compile-time discipline `AGENTS.md` asks for. Charting: uPlot/Lightweight Charts are small and fast; a full analytics suite would add hundreds of kilobytes and licence questions for a single chart.

**Cost:** One extra Railway service (~$5–20/month at beta) plus CDN egress that is negligible at this scale. The real cost is cognitive: a second language in the stack.

**Rejected:** *Full TypeScript stack including the backend* — would force quantitative and ML work into a second Python service immediately, i.e. either duplicated financial logic or a premature service split, both forbidden by `AGENTS.md`. *Server-rendered Python templates + HTMX* — genuinely cheaper (one language, one deployable) and a legitimate option for private beta; declined because the instrument chart, the pending-research pane and later Decision surfaces will fight the model, and because a thin client can be swapped later at low cost. *SPA without SSR* — loses server-controlled framing. **Reopen if:** the second deployable proves to be pure overhead during beta (AD-03, CH-07).

### 15.2 Backend

**Choice:** Python 3.12, FastAPI, Pydantic v2 for boundary validation, SQLAlchemy Core-leaning data access, Alembic migrations, mypy strict on domain and kernel modules, Ruff.

**Reasoning:** Atlas's differentiating logic is quantitative and ML-bound. Choosing anything else guarantees that either the quant/ML work lives in a second language (duplicate financial logic) or the numeric authority is split. FastAPI gives typed boundaries and async I/O for the vendor/LLM fan-out. Pydantic at the edges plus dataclass-style domain types keeps validation at the boundary rather than smeared through the domain. Preferring SQLAlchemy Core patterns over deep ORM magic keeps bitemporal queries explicit — as-of queries written by an ORM's lazy loading are how look-ahead bugs get introduced invisibly.

**Cost:** Neutral on infrastructure. Python's slower per-request throughput is irrelevant at beta volumes and addressable by replicas.

**Rejected:** *Node/TypeScript backend* (see 15.1); *Go* (excellent operationally, poor numeric/ML ecosystem, would push all analysis into a Python sidecar); *Django* (heavier conventions, ORM-centric patterns that obscure bitemporal reads, admin surface that invites unaudited data mutation). **Reopen if:** API throughput becomes the dominant cost, which would be a good problem.

### 15.3 Database

**Choice:** PostgreSQL 16, managed, single instance, schema-per-module, month-range partitioning on time-series tables, `pgvector` **installed only when retrieval requires it** (§15.7).

**Reasoning:** ADR-001 already selects Postgres and the workload agrees: mixed relational, JSON (raw payload metadata), modest time-series and eventually vector search, all under one transaction manager. Volumes (§11.1) do not justify anything more exotic. Correctness benefits: `NUMERIC` exact decimals, `timestamptz`, exclusion/uniqueness constraints for effective-dated rows, and transactional job enqueue.

**Cost:** ~$5–25/month at dev/beta; grows with storage and instance size at SaaS scale. Storage is dominated by bars and by retained raw payload metadata; the payloads themselves live in cheap object storage.

**Rejected:** *TimescaleDB* — attractive compression and continuous aggregates, but adds an extension dependency, migration risk and platform constraints for a dataset that fits ordinary Postgres; **reopen if** bar volumes exceed a few hundred million rows or intraday data arrives (D3). *ClickHouse / DuckDB-as-primary* — wrong fit for transactional user data. *Separate analytics warehouse* — unjustifiable cost now; the intended path is **Parquet on object storage queried with DuckDB** from the worker when backtesting scale demands it, which costs storage only. *MongoDB* — the domain is relational and correctness-critical.

### 15.4 Cache and queue

**Choice for v0.1:** **No Redis.** Caching uses in-process LRU plus Postgres-backed read models (§12). The job queue is a **Postgres table with `SELECT … FOR UPDATE SKIP LOCKED`** semantics via a Postgres-backed queue library (e.g. Procrastinate) or a small purpose-built runner.

**Reasoning:** Three arguments, in order of importance. (1) **Correctness:** enqueueing a job in the same transaction as the domain write eliminates a whole class of lost-work and double-work bugs; with Redis this requires an outbox table anyway — so Redis adds a component *and* keeps the table. (2) **Simplicity and cost:** one fewer paid service, one fewer failure mode, one fewer thing to secure, for a system with single-digit users and a nightly batch. (3) At v0.1 throughput (thousands of jobs per day, not per second) Postgres queueing is uncontroversially sufficient.

**Cost:** Saves roughly $10–25/month at beta and a component's worth of operational attention. Adds modest write load to Postgres.

**Rejected / deferred:** *Redis for cache + queue* — ADR-001 says Redis "may be used", so this is a permitted narrowing rather than a contradiction (recorded as conflict C-03). **Introduce Redis when** any of: multiple API replicas need a shared response cache; distributed rate limiting is required; queue throughput or oldest-job-age metrics degrade; ephemeral high-churn keys start bloating Postgres. That is a stage-2 trigger (§20.2), not a v0.1 need. *Celery* — heavyweight, Redis/AMQP-bound, historically awkward with async code. *SQS/Cloud Tasks* — cross-cloud dependency for no benefit here. **Maturity risk acknowledged:** a Postgres-queue library is a smaller ecosystem than Celery; the mitigation is that the `JobQueue` port is narrow (enqueue, claim, complete, fail, defer), so replacing the implementation is contained (AD-04).

### 15.5 AI / LLM integration

**Choice:** A single first-party **LLM gateway module** wrapping one hosted provider's API directly, with schema-constrained (structured) outputs, a versioned prompt registry stored in the database, a two-tier model policy (a small cheap model for extraction and classification, a stronger model for synthesis), hard per-request and per-day token budgets, and full artifact recording. **No agent framework.**

**Reasoning:** Everything Atlas needs from an LLM in v0.1 is one call with a constrained schema, plus validation. LangChain/LlamaIndex-style frameworks add abstraction layers between Atlas and the exact bytes sent to a third party — which is precisely the boundary Atlas must audit and redact (§19.7) and version (FR-23). The gateway is also the single choke point for the egress filter, cost accounting and provenance, so it should be thin, ours and boring. Provider choice is deliberately deferred to AD-11/D17 because the hard requirement is contractual (zero retention, no training on inputs), not technical; the gateway's port keeps swapping cheap.

**Cost:** Purely variable and the largest controllable variable in the model (§21). Controls: artifact caching by input digest (§12.5), nightly warm-up limited to watchlist and holdings, small-model-first routing, prompt-length discipline via retrieval budgets, per-user daily caps, spend alerting.

**Rejected:** *Self-hosted open-weight models* — GPU cost far exceeds hosted API spend at Atlas's volumes, and quality for cited summarisation is worse; reopen only if token spend dwarfs a GPU commitment or if data-boundary rules forbid third-party processing. *Fine-tuning* — no training data, no need; retrieval plus schema constraints solves the v0.1 problem. *Multi-provider abstraction with two live providers* — a premature abstraction; one provider behind a port is enough.

### 15.6 Quantitative computing and machine learning

**Quant choice:** Pure Python functions over NumPy and pandas, with `exchange_calendars`/`pandas-market-calendars` for session arithmetic, exact `Decimal` for money paths, and **property-based tests** (Hypothesis) on invariants (weights sum to one over the priced subset; adjustment factors compose; trading-day arithmetic round-trips).

**Reasoning:** The v0.1 calculation surface is small (valuation, weights, P&L vs cost, concentration, adjustment factors) and must be *provably* right; that argues for tiny, pure, testable functions rather than a framework. Session arithmetic must come from a maintained calendar library — hand-rolled holiday logic is a recurring source of financial bugs, and POD-4's "1–20 trading days" is meaningless without it.

**ML choice (future stage, boundary only):** scikit-learn baselines first with an explicit naive baseline as required by `AGENTS.md`; gradient boosting (LightGBM) when a baseline is beaten honestly; **no deep learning** in early stages; a **first-party model registry** (a `model_versions` table plus artifacts and a model card in object storage) rather than an MLflow server; training runs as worker jobs on CPU, reading only through the point-in-time gate.

**Reasoning:** The stated requirements (defined target, horizon, training/validation methodology, OOS evaluation, baseline comparison, version, metrics) are *documentation and lineage* requirements, not platform requirements. A registry table with enforced non-null fields satisfies them at near-zero cost; an ML platform would add a service, a database and a bill before the first model exists. **Reopen if** experiment volume makes manual lineage unmanageable.

**Cost:** Zero incremental at v0.1. Later ML training is bounded worker CPU time; if a GPU is ever needed it should be rented per-run, not held.

**Rejected:** *Polars/DuckDB as the primary compute layer* — better at scale, unnecessary at v0.1 volumes and weaker calendar/ecosystem interop; the natural first place they earn their keep is batch feature computation and backtests, where they can be introduced behind the same functions. *A feature store product* — the point-in-time gate plus a versioned feature table is the 5% of a feature store Atlas needs. *Notebooks as production* — research only; nothing user-facing runs from a notebook.

### 15.7 Vector search

**Choice:** **Defer.** No embeddings and no vector index in v0.1 unless D7 admits a document corpus. When it does: `pgvector` in the existing Postgres with an HNSW index, chunk-level rows carrying source locator, as-of and document version, and **hybrid retrieval** (keyword/full-text plus vector) rather than vector-only.

**Reasoning:** If D7 limits the corpus to prices and fundamentals, retrieval is a set of typed structured queries and vector search would be infrastructure in search of a problem. If documents are admitted, the expected corpus (filings and news for a few thousand instruments) is small enough that pgvector in the same database beats a dedicated vector service on cost, operations and — crucially — the ability to join a chunk to its instrument and as-of transactionally. Hybrid retrieval because citation quality on financial text depends on exact identifiers (tickers, line-item names) that embeddings blur.

**Cost:** $0 while deferred; pgvector adds storage and index memory only. A managed vector service would add $25–100+/month for no capability Atlas can currently use.

**Rejected:** Pinecone / Weaviate / Qdrant as a separate service — reopen only if corpus size or query volume makes in-database ANN the bottleneck.

### 15.8 Object storage

**Choice:** S3-compatible object storage, **Cloudflare R2 recommended**, accessed through the `ObjectStore` port; bucket versioning on; lifecycle rules to colder tiers; server-side encryption.

**Reasoning:** Raw payload preservation is a hard rule (`AGENTS.md` 7) and object storage is the right medium — cheap, immutable, content-addressable. R2's zero egress fee matters specifically because replay-from-raw and future backtests read large volumes repeatedly; on egress-charging providers, the correct architectural behaviour (replay often) becomes the expensive one, which is a bad incentive to build in.

**Cost:** Cents to low single-digit dollars per month at dev and beta; tens of dollars at SaaS scale. Compression and content-addressing prevent duplicate storage of identical payloads.

**Rejected:** *AWS S3* — fine, but egress pricing penalises replay; keep as the fallback given the S3-compatible port. *Platform volumes* — not durable enough, not versioned, not lifecycle-managed. *Storing payloads in Postgres* — inflates the expensive tier and backups.

### 15.9 Testing

**Choice:** pytest as the base; **Hypothesis** property tests for the calculation kernel; **golden-fixture tests** for vendor adapters using recorded payloads (no live network in unit or CI tests); a **frozen/injected clock** everywhere (the `Clock` port); **point-in-time leakage tests** that assert a model/feature read at `as_of` cannot observe a row with `observed_at > as_of`; **authorisation tests** asserting cross-tenant denial per user-scoped endpoint; an **LLM evaluation harness** that runs against recorded fixtures and asserts the validators reject ungrounded, uncited and directive outputs; Playwright for a handful of critical E2E journeys (J1, J2, J4, J5, J7); Alembic migration up/down tests against a disposable database.

**Reasoning:** This mirrors the actual risk register rather than chasing coverage. The four test families that earn their keep are calculation correctness (NFR-1, AC-13/15), authorisation (FR-3), point-in-time/leakage (NFR-13), and AI guardrails (FR-25, AC-21). Live-network tests are banned because a vendor outage must not turn CI red and because vendor quotas are a real cost.

**Cost:** CI minutes are free-tier at this scale. LLM evaluation runs against fixtures, so it costs nothing per commit; a small live smoke suite runs on a schedule with a token cap.

**Rejected:** Coverage percentage as a gate (rewards testing trivia); mocking the database in domain tests (bitemporal SQL is exactly what must be exercised — use a real disposable Postgres); recording live LLM calls in CI.

### 15.10 Deployment and CI/CD

**Choice:** Railway (ADR-001) with three services (web, api, worker), one managed Postgres, platform cron for the scheduler, R2 as an external dependency. GitHub Actions for CI: lint, type-check, import-boundary contracts, unit/property tests, integration tests against a disposable Postgres, migration tests, secret scanning, dependency audit, container build. Deploy on merge to main after CI passes; migrations run as an explicit pre-deploy step with an expand/contract discipline (no destructive migration in the same release as the code that stops using a column). Single region; infrastructure configuration kept as declarative files in `infrastructure/` rather than console clicks.

**Reasoning:** Railway is already the platform decision, and its main virtue here is that it removes an entire ops workstream at a cost that is trivial relative to a solo/small team's time. Three services rather than one because the worker's failure and scaling profile genuinely differs from the API's, and because the worker is the credential-holding egress boundary (§3).

**Cost:** Dev ~$5–20/month, beta ~$40–120/month, small SaaS ~$250–600/month (§21). Platform lock-in is modest because all three services are ordinary containers plus a standard Postgres.

**Rejected:** *Kubernetes* — enormous complexity for three containers. *AWS ECS/Fargate + RDS* — cheaper at large scale, materially more setup and IAM surface now; the migration path exists precisely because the containers are plain. *Serverless functions* — a poor fit for long-running ingest and research jobs and for connection-pool discipline. *Two-region active-active* — contradicts NFR-7's stated modesty.

### 15.11 Summary

| Area | v0.1 choice | Main alternative declined | Reopen trigger |
| --- | --- | --- | --- |
| Frontend | Next.js + TS, thin client | Python templates + HTMX (cheaper) | Second deployable proves to be overhead |
| Backend | Python 3.12 + FastAPI | TypeScript backend | Throughput dominates cost |
| Database | PostgreSQL 16, schema-per-module, partitioned | TimescaleDB; warehouse | >few hundred M rows; intraday data |
| Cache | In-process + Postgres read models | Redis | Multiple replicas; distributed rate limits |
| Queue | Postgres SKIP LOCKED queue | Celery + Redis | Queue age/throughput degradation |
| Quant | NumPy/pandas pure functions + Hypothesis | Polars/DuckDB | Batch feature/backtest scale |
| ML | scikit-learn + first-party registry | MLflow platform | Unmanageable experiment lineage |
| AI/LLM | Thin first-party gateway, hosted API | LangChain; self-hosted models | Data-boundary or cost inversion |
| Vector search | Deferred; pgvector when needed | Managed vector DB | Corpus/query scale |
| Object storage | R2 (S3-compatible) | S3 | Contractual or regional need |
| Testing | pytest + Hypothesis + fixtures + leakage/authz suites | Coverage gates | — |
| Deployment | Railway, 3 services, GitHub Actions | Kubernetes; AWS | Scale or compliance boundary |

---

## 16. Data architecture

Ten data classes, each with a defined mutability rule, a provenance rule and a reproducibility rule. The layering is strict: a later layer may only be derived from earlier layers, and every derivation records what it consumed.

```
 (1) RAW              immutable vendor payloads + request metadata            object storage
      │  pure normalisation (versioned mapping)
 (2) NORMALISED       canonical bitemporal facts: bars, actions, fundamentals  Postgres, append-only
      │  deterministic calculation (versioned)
 (3) DERIVED          adjustment factors, returns, sessions aggregates         Postgres, recomputable
      │  point-in-time feature computation                            [future]
 (4) FEATURES         feature values with as_of + feature_set version          Postgres, append-only
      │  dataset assembly                                             [future]
 (5) MODEL INPUTS     immutable snapshot referenced by digest                   object storage
      │
 (6) AI ARTIFACTS     prompts, bundles, completions, validation verdicts        Postgres + object storage
      │  extraction of sourced claims
 (7) EVIDENCE         addressable, cited, as-of claims                          Postgres, append-only
      │  consumed by                                                  [future]
 (8) PREDICTIONS      target, horizon, model version, uncertainty              Postgres, append-only
      │                                                               [future]
 (9) DECISIONS        POD-10 field set + citations                              Postgres, append-only
      │  scored later by the outcome job                              [future]
(10) OUTCOMES         realised result, scoring method version, evaluated_at     Postgres, append-only
```

### 16.1 Raw data

Immutable, compressed, content-addressed vendor responses plus the request that produced them (endpoint, parameters, vendor, credentials **reference** not value, received-at, HTTP status, vendor-reported timestamps). Never edited, never deleted by user action, retained under D10 with pinning (§11.5). Purpose: replay. Any normalisation defect is fixed by shipping a new mapping version and re-deriving, which is impossible if raw is lost.

### 16.2 Normalised data

Canonical, vendor-neutral facts with the bitemporal key set:

| Field group | Intent |
| --- | --- |
| Subject | instrument id (Atlas surrogate), and for fundamentals the issuer and period |
| `event_time` / `session_date` / `period_end` | When the fact was true in the world |
| `effective_from` (`as_of`) | The date from which the fact applies (e.g. corporate action effective date, macro reference period) |
| `observed_at` | The instant Atlas learned it — the axis that makes look-ahead prevention possible |
| `source_ref` | Vendor, feed, raw payload hash, mapping version |
| `revision` / `supersedes` | Vintage lineage for revised values (§17.6) |
| `quality` | Validation verdict, anomaly flags |

Append-only. "Latest known value as of T" is a query (`max(observed_at) ≤ T`), not a mutable column. This costs some query complexity and a little storage; it buys every reproducibility property in this document.

### 16.3 Derived data

Deterministically computed from normalised data: cumulative adjustment factors, adjusted price series, returns, rolling statistics, session aggregates. Every derived row records `calc_version` and an `input_digest`. Derived data is **disposable by definition** — it can always be recomputed — which makes recomputation the standard remedy for a calculation bug and makes it safe to materialise for performance.

### 16.4 Features (future)

A feature value is `(feature_id, feature_set_version, subject, as_of, value, computed_at, input_digest)`. Two rules matter: features are computed only through the point-in-time gate, and a feature's definition is versioned so a stored value can never be silently reinterpreted. This is the minimum viable feature store; no platform required (§15.6).

### 16.5 Model inputs (future)

A training or inference run references an **immutable dataset snapshot** identified by a digest, stored in object storage, together with the as-of that produced it and the row-level provenance needed to rebuild it. `AGENTS.md` 8 ("every prediction traceable to its model version, inputs and timestamp") is satisfiable only if inputs are addressable, not merely describable.

### 16.6 AI research artifacts

Per artifact: request context, prompt version, model id and parameters, retrieval bundle digest and its stored content **as sent after redaction**, raw completion, token counts and cost, validation verdict with per-rule results, and status (`valid` | `rejected` | `insufficient_sources`). Rejected artifacts are retained — they are the audit trail proving the guardrails ran, and the dataset for improving them.

### 16.7 Evidence

The pivotal record. Per Evidence: source identity and locator (URL, document id + section, or a structured-fact reference), excerpt or structured value, `as_of`, optional instrument, optional horizon (POD-4 vocabulary), producing artifact reference, integrity hash of the excerpt, and creation instant. Citation edges are a separate relation whose subject is polymorphic (artifact in v0.1; prediction, decision and market context later) — this is the specific extension joint that PRD R12 exists to protect.

Evidence has no outcome and no truth score (PRD §20.3 rule 6). It may be superseded (a newer excerpt from a revised document) but is never edited.

### 16.8 Predictions (future)

Target definition, horizon, model version, input snapshot reference, issued-at, uncertainty representation (interval or distribution, never a bare point estimate), cited Evidence/Market Context, and a **scheduled scoring instant** written at issuance. Writing the scoring schedule at issuance — rather than intending to score later — is what makes `AGENTS.md` 9 structural.

### 16.9 Decisions (future)

The POD-10 field set as typed fields, not prose: cited Evidence, uncertainty, risk, counter-thesis, invalidation conditions, entry scenarios, exit scenarios, position sizing. Sizing and risk numbers are computed in the calculation kernel (L4); the LLM may draft narrative fields only. A Decision without a citation edge and a scoring schedule fails a database-level constraint rather than a code review.

### 16.10 Outcomes (future)

Realised result, scoring method version, evaluated-at, status (`pending` | `scored` | `void_with_reason`). Attached to Predictions and Decisions only. Void requires a recorded reason (e.g. the instrument was delisted) so silence is never an acceptable outcome.

### 16.11 Point-in-time reproducibility

"What did Atlas know at time T?" must be answerable for every class above:

| Class | Mechanism |
| --- | --- |
| Vendor facts | `observed_at` filter over append-only rows; prior vintages retained |
| Derived values | Recompute from the as-of view with the recorded `calc_version` |
| User holdings | **Effective-dated holdings plus a change log** — a portfolio snapshot at T is reconstructible (AD-08) |
| Universe | Effective-dated universe membership and listing status (§17.8) |
| AI artifacts | Bundle content, prompt version and model id stored per artifact |
| Evidence | Immutable with `as_of` and integrity hash |
| Predictions/Decisions | Input snapshot digests plus citation edges |

Two consequences worth stating plainly. **First**, user-editable holdings must be effective-dated in v0.1 even though the product shows only "now" — retrofitting history onto a mutable table is impossible, and without it no future outcome scoring or paper-trading reconciliation can say what the book was when a Decision was made. This is a small, cheap v0.1 obligation with a large future payoff (AD-08). **Second**, third-party LLM behaviour is *not* reproducible: the same prompt may produce different output later. Atlas therefore reproduces the *inputs and the recorded output*, not the generation. That limit must be stated in the provenance UI rather than implied away.

---

## 17. Financial-data correctness

The requirements in `AGENTS.md` and PRD NFR-13 are only as real as the mechanisms behind them. Each item below names the mechanism and the test.

### 17.1 Timestamps

- Store UTC instants (`timestamptz`); naive timestamps are rejected at the boundary. The `Clock` port is the only source of "now" so tests can freeze time.
- Three distinct time axes, never conflated: **event time** (when the market fact occurred), **publication time** (when the vendor released it), **observation time** (when Atlas ingested it). Ingest records all three when the vendor provides them.
- Bar timestamp convention (interval-start vs interval-end) is normalised at ingest, documented per feed, and asserted by adapter tests. This is a classic silent off-by-one-session defect.
- Every user-visible figure carries its as-of; the API returns as-of per figure, not once per page (FR-9, NFR-2).
- **Test:** adapter fixtures assert the convention; a UI contract test asserts no numeric field is rendered without an accompanying as-of.

### 17.2 As-of dates

- Bars: `session_date` plus the exchange-local session identity.
- Fundamentals: `period_end` **and** `filing_date` **and** `observed_at`, with restatement lineage. A Q2 figure known only after its filing date must not be visible before it (§17.9).
- Macro (future): reference period, release date and vintage — the same three-axis pattern.
- Corporate actions: announcement date, ex-date, record date, pay date, effective date; adjustments key off the ex/effective date, not the announcement.
- Every read path used by models accepts an explicit `as_of`; user-facing reads default to "now" but pass the same gate.

### 17.3 Market sessions

- Exchange calendars come from a maintained library, not hand-written holiday lists: regular sessions, holidays, half-days, early closes, and the historical calendar for backfills (holiday rules change over time).
- POD-4's "1–20 trading days" is computed in **trading-day arithmetic** in the calculation kernel; calendar-day arithmetic on horizons is a defect.
- Staleness is evaluated against the calendar: data is not stale at 03:00 on a Sunday, and a missing bar an hour after a Tuesday close is an alert. Freshness monitoring uses the expected publication window per feed (§13).
- **Extensibility joint (conflict C-07):** the calendar is a property of the **venue**, and the venue model reserves a `continuous` calendar type for 24/7 markets. Crypto therefore joins as instrument class + venue with a continuous calendar rather than forcing an exception through the session logic. Options join as an instrument class with contract terms (underlying, expiry, strike, right, multiplier) and their own venue calendar; the bar/fact model is keyed by instrument id and needs no change.

### 17.4 Corporate actions

- Stored as first-class typed events: forward and reverse splits, cash and special dividends, stock dividends, spin-offs, mergers/acquisitions, ticker and name changes, exchange changes, delisting.
- Adjustment factors are derived (§16.3) as cumulative products with a `calc_version`, recomputed when a new action arrives or a prior action is revised.
- **v0.1 does not apply actions to user holdings** (FR-18) — the user is responsible for quantities. It **does** ingest and store actions, because charts must be labelled correctly (FR-10), because symbol changes must not orphan instrument references, and because later backtests cannot invent history that was never captured. This adds v0.1 ingest scope beyond a literal reading of the PRD and is recorded as conflict **C-05** with a recommendation, not silently adopted.
- Symbol changes update `symbol_history` while the Atlas instrument id stays stable, so watchlists, holdings, notes and Evidence survive a reticker.

### 17.5 Adjusted vs unadjusted prices

- **Unadjusted is canonical and immutable.** Adjusted series are derived views carrying their adjustment version and adjustment kind.
- Two distinct adjustment kinds, never blended: **split-only** (price continuity) and **total-return** (splits + dividends reinvested). Mixing them produces wrong long-horizon comparisons.
- Every series exposed by the API declares which kind it is; the UI must label it (FR-10, AC-8). A chart of unlabelled "prices" is a defect.
- P&L vs user cost basis uses the price series consistent with the user's entered cost — and because v0.1 does not auto-adjust holdings, the UI must say P&L is versus user-entered cost and may be wrong after a split until the user corrects quantities (FR-17, FR-18).
- **Test:** a fixture with a known 4:1 split asserts split-only continuity, total-return divergence, and that unadjusted rows are byte-identical before and after the adjustment recompute.

### 17.6 Revisions

- Append-only vintages: a revised fundamental value, a restated statement or a corrected bar is a **new row** with a later `observed_at` and a `supersedes` link. Nothing is updated in place.
- "Current" views select the latest vintage as of a given instant; "as it was known" views select the latest vintage as of a past instant. Both are the same query with a different parameter — one code path, no special-case reporting mode.
- Revision arrival is a metric; a high revision rate on a feed is a data-quality signal worth alerting on.

### 17.7 Data freshness

- Per-feed watermarks, an expected-publication schedule derived from the market calendar, and a computed staleness state (`fresh` | `stale` | `unavailable`) exposed through the API and rendered as a state, never as a silent old number (NFR-8, R6).
- Delayed data is labelled with its delay; EOD data is labelled as end-of-session. The words "live" and "real-time" are forbidden in product copy while D3 is unresolved (FR-11, AC-9).
- Cache TTLs are derived from the data's as-of and the session state, not from wall-clock convenience (§12).

### 17.8 Survivorship bias

- The `instruments` module retains **delisted and renamed instruments permanently** and records listing status with effective dates plus universe-membership history with effective dates.
- v0.1 excludes delisted and OTC names from **search and the tradeable universe** (PRD A6) while still **storing** them. Exclusion is a presentation and universe-membership rule, not a deletion rule — recorded as conflict **C-06**.
- Rule for all future universe construction: a historical universe is built from membership as of the historical date, never from "instruments currently active". A code path that filters on current status when building a historical set is a defect.
- **Test:** a universe query at a past date must include an instrument that was delisted afterwards.

### 17.9 Look-ahead bias

Five mechanisms, in increasing order of strength:

1. **Mandatory `as_of` parameter** on every repository method used by quant, feature, prediction and backtest code. No default value — omission is a type error, not a silent "now".
2. **The point-in-time gate:** that repository layer filters `observed_at ≤ as_of` unconditionally, and there is no bypass method. Ordinary product reads use a separate, clearly named "latest" interface so the two intentions can never be confused by accident.
3. **Per-feed availability lag (embargo):** facts become visible only after their realistic availability instant (filing date, vendor publish lag), configured per feed rather than assumed.
4. **Trading-day-aware alignment** so a "next 5 trading days" target cannot read a same-session revision.
5. **Leakage tests in CI:** for a sample of as-ofs, assert that no row returned has `observed_at > as_of`, and that a feature computed at T is unchanged when data observed after T is inserted. This last test is the one that catches real leakage.

---

## 18. AI architecture

The design goal is narrow and non-negotiable: **AI agents may read, reason and draft; they may never be the source of truth for a number, and they may never write to a domain table.**

### 18.1 Five separated layers

```
┌──────────────────────────────────────────────────────────────────────────────┐
│ 5  USER-FACING GENERATION                                                    │
│    Rendering, provenance UI, disclaimer chrome, guardrail-filtered copy.      │
│    Shows only artifacts with status = valid. Never calls an LLM inline.       │
├──────────────────────────────────────────────────────────────────────────────┤
│ 4  AI REASONING (LLM)                                                        │
│    Interprets, summarises, structures, drafts narrative fields.               │
│    Inputs: a typed context bundle. Tools: read-only, whitelisted.             │
│    MAY NOT: compute, aggregate, infer a number, assert an unsourced claim,    │
│    issue a directive, write anything.                                        │
├──────────────────────────────────────────────────────────────────────────────┤
│ 3  RETRIEVAL (deterministic)                                                 │
│    Structured queries (instruments, marketdata, fundamentals) + document      │
│    retrieval if D7 permits. Every element carries source locator + as_of.     │
│    Output: a context bundle with a digest. No model involved.                 │
├──────────────────────────────────────────────────────────────────────────────┤
│ 2  QUANTITATIVE MODELS                          [thin in v0.1, future growth] │
│    Indicators, statistics, later factors and ML inference. Versioned,          │
│    deterministic given inputs, point-in-time gated.                          │
├──────────────────────────────────────────────────────────────────────────────┤
│ 1  DETERMINISTIC CALCULATION KERNEL                                          │
│    Money, weights, P&L, concentration, adjustments, trading-day arithmetic.    │
│    Pure, property-tested, decimal-exact. THE numeric authority.              │
└──────────────────────────────────────────────────────────────────────────────┘
                   Numbers flow strictly upward: 1,2 → 3 → 4 → 5.
                   Nothing flows downward from 4 into 1, 2 or any domain table.
```

### 18.2 The tool contract for future agents

When AI research agents arrive (AI Decision Support and beyond), they interact with Atlas through a **capability-scoped, read-only tool interface** over layers 1–3, not through database access or free-form code execution:

| Property | Rule |
| --- | --- |
| Read-only | No tool mutates domain state. An agent's only output is a draft artifact awaiting validation |
| Typed and schema-constrained | Tool inputs and outputs are schemas; free-text numeric answers are not a tool result shape |
| Numbers are returned, never requested | An agent asks "portfolio weights for user X as of T" and receives kernel-computed values; it cannot ask the model to compute them |
| Tenant-scoped | Tool calls carry the principal; the same tenancy guard applies as to HTTP requests |
| As-of-scoped | Every tool call carries an as-of and passes the point-in-time gate |
| Budgeted | Per-request token, tool-call-count and wall-clock ceilings; exceeded budget fails the job rather than degrading quality silently |
| Logged | Every tool call recorded with arguments digest and result digest as part of the artifact |
| Approval-gated for emission | Drafts of Decisions require deterministic field computation plus validation plus, per `AGENTS.md`, human approval before any user-facing emission |

### 18.3 Validators (the enforcement layer)

| Validator | Rejects when | Requirement |
| --- | --- | --- |
| Citation | A claim presented as factual has no bundle source | FR-23, FR-25, AC-21 |
| Numeric grounding | A number in the output does not appear in the bundle within tolerance, or was not produced by layers 1–2 | AC-16, `AGENTS.md` AI principles |
| Directive language | Output contains buy/sell/hold/enter-at/target-price/position-size directives | FR-22, AC-4 |
| Certainty language | Output asserts a future outcome without qualification | FR-5, NFR-3 |
| Horizon consistency | Content contradicts the lens it was generated for | FR-20, FR-21 |
| Schema | Output violates the artifact schema | Structural |
| Scope | Output references instrument classes or objects outside v0.1 (options, crypto, prediction, decision) | FR-N3, FR-N5, FR-N6, AC-23/24/25 |

Validators **reject**; they do not rewrite. A rejected artifact yields an honest "cannot support this from available sources" state. Rejection rates are monitored (§13); a rising rate is a prompt or corpus problem, not a reason to loosen a validator.

### 18.4 Prompt, model and artifact versioning

Prompt templates live in the database as versioned rows (not in prose in code) with an id referenced by every artifact; model id and parameters are recorded per call; the artifact cache key includes both, so changing a prompt or model naturally invalidates cached output rather than mixing generations. Provider swaps are recorded on the artifact so a later reader can see which generation produced which text.

### 18.5 Why this does not become "the LLM decides"

Three structural facts, not policies: the LLM gateway is importable only by the `research` module (§4.1); no LLM output path writes to `portfolio`, `marketdata`, `quant`, `ml` or `predictions`; and the only numbers reaching a user came from layers 1–2 and are verified by the grounding validator before display. A future Decision object gets its narrative from layer 4 and its arithmetic (sizing, risk figures) from layer 1 — the field-level split is in the schema, so a Decision cannot be emitted with a model-authored number in a numeric field.

### 18.6 What is deliberately not built

No autonomous multi-step agent loops in v0.1 (single call plus validation is sufficient for F-10 and far cheaper to audit); no chat interface (invites the recommendation-shaped UI PRD §20.6 forbids); no LLM-generated SQL against domain data (unbounded correctness and security surface); no fine-tuning; no LLM in any synchronous user request path.

---

## 19. Security

### 19.1 Threat model (abbreviated)

Assets: user credentials and sessions, portfolio holdings and cost basis, private notes, vendor and LLM API keys, the integrity of stored facts and Evidence. Principal threats: account takeover, cross-tenant data access, credential leakage through logs or the client bundle, prompt-injection-driven data exfiltration through the LLM path, and silent data corruption. Non-threats in v0.1: insider trading surveillance, order-flow manipulation, custody of funds (Atlas holds no money and executes nothing).

### 19.2 Authentication

See §10.1. Additional controls: session expiry and idle timeout; server-side session revocation on sign-out and on credential change; rate limiting and lockout on authentication attempts; single-use, short-lived magic-link tokens stored hashed; no security questions; no plaintext credential recoverability (NFR-4).

### 19.3 Authorisation and tenant isolation

Deny-by-default repository tenancy guard (§10.2); `user_id` on every user-owned row; reference data separated by schema so it needs no filter; cross-tenant denial tests per user-scoped endpoint as a CI gate; user-scoped cache keys always include the principal (§12.4); background jobs carry an explicit principal and are subject to the same guard; an operator's read of user data is an audited action, not an ambient capability. RLS deferred as defence-in-depth (AD-13).

### 19.4 Secrets

Injected as environment variables from the platform's secret store; never in the repository, never in the web bundle, never in logs (§19.6); vendor and LLM credentials exist **only in the worker container**; secret scanning (gitleaks-class) as a CI gate plus a pre-commit hook; documented rotation procedure and rotation on any suspected exposure; local development uses an untracked env file with fixture-backed offline modes so a developer does not need production credentials to work.

### 19.5 API security

TLS-only with HSTS; strict CSP and standard security headers; CSRF protection for cookie-authenticated mutations; schema validation on every input with allowlisted fields; explicit output serialisation so a schema addition cannot accidentally expose a field; per-user and per-IP rate limits; idempotency keys on mutating endpoints; pagination limits; no PII or identifiers in URLs where a body will do; dependency vulnerability audit and SBOM in CI; the web client holds no capability the API does not re-verify (`AGENTS.md`: frontend validation is never sufficient).

### 19.6 Data privacy and classification

| Class | Examples | Handling |
| --- | --- | --- |
| Public | Instrument identity, prices, filings | Freely cacheable, shareable with the LLM provider |
| Internal | Prompt versions, job metadata | Not user-visible; no third-party egress |
| Confidential | Email, holdings quantities, watchlists, notes | Encrypted at rest, tenancy-guarded, redacted from logs, LLM egress only under §19.7 |
| **Sensitive** | **Cost basis**, credentials, session tokens | Never sent to any third party under any configuration; redacted everywhere; cost basis is technically blocked from the LLM path, not merely discouraged |

Also: minimal PII collection (email only); user data export and deletion paths; log redaction by field classification; encryption at rest via the managed database and object storage; encryption in transit everywhere.

### 19.7 LLM data boundaries

The egress filter in the LLM gateway is the single enforcement point (§6.3 step 2):

1. A **classification allowlist** decides what may be included in a bundle. Cost basis is on a hard denylist (PRD D17 default). Holdings quantities and notes require an explicit user action or recorded consent; the default research path uses instrument identity and public facts only.
2. Every bundle is recorded **as sent, post-redaction**, so what crossed the boundary is auditable rather than inferred from the prompt template.
3. Provider terms must include zero retention and no training on inputs (§9.2); this is a contractual requirement recorded as AD-11.
4. **Prompt-injection containment:** retrieved third-party document text is untrusted input. It is delimited and labelled as data, tools are read-only and tenant-scoped, outputs are schema-constrained, and the validators reject any output whose claims or numbers do not trace to the bundle. Injected instructions therefore cannot cause a write, cannot cause an unsourced claim to be displayed, and cannot exfiltrate data the egress filter never included.
5. Users are informed that research is third-party processed (PRD §19 product rule); the consent flag lives in the `identity` module.

### 19.8 Audit logging

An append-only `audit` schema, separate from application logs, recording: authentication events, portfolio and watchlist mutations (with before/after digests), note access patterns for operator reads, AI artifact creation and validation verdicts, ingest runs and replays, universe changes, operator actions, model promotion and (later) Decision emission and outcome scoring. Each entry carries actor, action, resource, instant and request/job correlation id. No secrets, no cost basis values, no note bodies — digests and references only. Optional hash-chaining for tamper evidence when the first external user is admitted. Retention outlives the operational log retention because its purpose is forensic and compliance-adjacent.

---

## 20. Scalability and evolution

The question is not "can this scale" but "what is the smallest change at each stage, and what evidence justifies it".

### 20.1 Stage 0 — development / single user

One API process, one worker, local Postgres in a container, object storage against a live bucket or a local S3-compatible emulator, all vendor and LLM calls behind fixture-backed offline modes. Nightly ingest run by hand or by cron. Nothing about this stage constrains later stages because all scaling seams are already in place (stateless API, queued work, module boundaries).

### 20.2 Stage 1 → Stage 2 — private beta to small SaaS

Changes, in the order their triggers usually fire:

| Change | Trigger (evidence, not guess) |
| --- | --- |
| Multiple API replicas behind the platform load balancer | p95 latency degradation under concurrency while CPU-bound |
| Connection pooler (pgbouncer-class) | Connection count approaching the instance limit |
| **Introduce Redis** for shared response cache and distributed rate limiting | More than one API replica needs cache coherence, or per-user rate limits must be global |
| Split worker pools by queue class (ingest / research / future ML) | Research backlog delaying ingest, or ingest windows overlapping |
| Read replica for heavy read paths | Read contention measurably affecting write latency |
| Partition maintenance automation, colder tiering of old raw payloads | Storage growth curve |
| Precompute instrument read models nightly for the active universe | Instrument page latency at concurrency |
| Per-tenant LLM budgets and fair-share scheduling | Token spend concentration by user |

None of these is a re-architecture. All are configuration, replication or one new managed component.

### 20.3 Stage 3 — larger SaaS: extraction, only on a trigger

Extraction candidates in priority order, with the trigger that would justify each. Absent the trigger, extraction is forbidden by ADR-001 and `AGENTS.md` 3.

| Rank | Extraction candidate | Trigger | Why it is first |
| --- | --- | --- | --- |
| 1 | ML training and inference | Jobs requiring GPU or memory beyond the worker's envelope; training runs measured in hours | Genuinely different hardware and lifecycle; already isolated behind the `ml` module and the point-in-time gate |
| 2 | LLM research orchestration | Token spend or latency requiring independent scaling, cost isolation or a separate failure domain | Different failure profile and the only egress path that handles untrusted text |
| 3 | Market data ingestion | Vendor rate-limit orchestration or intraday volumes requiring dedicated throughput | Different scaling axis; append-only interface makes it a clean seam |
| 4 | Paper trading / broker gateway | Broker credentials and order handling demanding an isolated security and compliance boundary | Security boundary, not performance |

Everything else — identity, instruments, portfolio, watchlists, research surface, evidence, risk — stays in the monolith indefinitely. The seams that make extraction mechanical are already required: schema-per-module, no cross-module SQL, published interfaces, queued asynchronous work, and a transactional outbox pattern that a message broker could later back without changing callers.

### 20.4 What would *not* be introduced, and why

No event-streaming platform (a Postgres queue plus an outbox covers Atlas's ordering and volume needs for years); no service mesh; no GraphQL federation; no Kubernetes; no separate analytics warehouse before Parquet-plus-DuckDB is measurably insufficient; no multi-region before an availability commitment exists to justify it.

---

## 21. Cost model

**These are indicative planning estimates from public pricing understood at drafting, not quotes.** Every figure must be re-verified before any commitment, and market-data licensing (PRD D3) must be quoted contractually because it can dominate everything else. Ranges reflect genuine uncertainty, not padding.

### 21.1 Development (1 developer, no external users)

| Item | Type | Est. / month |
| --- | --- | --- |
| Platform: api + worker + web (dev sizes) | Fixed | $5–20 |
| Managed Postgres (small) | Fixed | $5–15 |
| Object storage (R2, < 20 GB) | Variable | $0–1 |
| LLM tokens (development and evaluation) | Variable | $10–40 |
| Market data (free/dev tier, D3 dependent) | Variable | $0–30 |
| CI, error tracking, metrics (free tiers) | Fixed | $0 |
| Domain, transactional email (dev volume) | Fixed | $2–5 |
| **Total** | | **≈ $40–110** (fixed ≈ $12–40) |

### 21.2 Private beta (≤ 50 users, EOD data, modest research volume)

| Item | Type | Est. / month |
| --- | --- | --- |
| Platform compute: api + worker + web | Fixed | $30–70 |
| Managed Postgres (with growth headroom + backups) | Fixed | $20–50 |
| Object storage + requests | Variable | $2–8 |
| Market data subscription (**D3, wide**) | Fixed-ish | $30–150 |
| LLM tokens (**dominant variable**) | Variable | $40–200 |
| Transactional email / identity provider | Fixed | $0–25 |
| Error tracking, metrics, uptime (paid-lite) | Fixed | $0–30 |
| Domain, TLS, misc | Fixed | $2–5 |
| **Total** | | **≈ $180–520** (fixed ≈ $85–330; variable ≈ $45–210) |

LLM spend is the metric to watch, and it is *not* proportional to user count — it is proportional to distinct `(instrument, horizon, prompt version, input digest)` combinations. Fifty users watching overlapping mega-caps cost barely more than five (§12.5). That property is an architectural choice, not luck.

### 21.3 Small SaaS (500–2,000 users)

| Item | Type | Est. / month |
| --- | --- | --- |
| Platform compute: 2–3 api replicas, worker pool, web | Fixed | $150–400 |
| Managed Postgres (larger instance + storage + replica) | Fixed | $80–250 |
| Redis (introduced at stage 2) | Fixed | $15–50 |
| Object storage + requests | Variable | $10–40 |
| Market data licence (**redistribution terms; can dominate**) | Fixed | $200–1,500+ |
| LLM tokens | Variable | $200–1,200 |
| Identity provider, email | Variable | $25–150 |
| Observability (metrics, traces, errors at volume) | Fixed | $50–200 |
| Backups, misc | Fixed | $20–60 |
| **Total** | | **≈ $1,000–4,600** (fixed ≈ $500–2,400) |

Indicative marginal infrastructure cost per active user, excluding market-data licensing: **roughly $0.40–2.00/user/month**, dominated by LLM tokens and mitigated by artifact sharing.

### 21.4 Cost controls that are architectural, not aspirational

1. **Artifact caching by input digest** (§12.5) — the single largest lever; shared across users because instrument research is not user-specific.
2. **Nightly precompute limited to instruments users actually hold or watch**, instead of on-demand generation or universe-wide sweeps.
3. **Small-model-first routing** for extraction and classification; the expensive model only for synthesis.
4. **Retrieval budgets** capping bundle size, which caps prompt cost at the source.
5. **Per-user and per-day token ceilings** with alerting, so a bug cannot produce a surprise invoice.
6. **Zero-egress object storage** so replaying raw data — the correct behaviour — is not financially punished.
7. **Declining paid components** (no Redis, no vector DB, no ML platform, no warehouse at v0.1) with named reopen triggers, which is a recurring saving of roughly $60–200/month at beta scale.
8. **EOD rather than intraday data** where the product permits (challenge CH-04) — a large, direct saving in both licensing and compute.
9. **Vendor-neutral adapters** so a price increase is a switching decision rather than a rewrite.

### 21.5 Cost risks

| Risk | Exposure | Mitigation |
| --- | --- | --- |
| Market-data licensing for a multi-user product (D3/D4) | Can exceed all other costs combined | Quote before beta; universe subset; EOD; no redistribution features until reviewed |
| LLM spend growth with universe breadth | High | Caps, caching, small-model routing, watchlist-scoped warm-up |
| Storage growth from raw payload retention (D10) | Moderate | Compression, content-addressing, colder tiers, pinning-aware expiry |
| Observability bills at volume | Moderate | Sampling, metric cardinality discipline |
| Premature infrastructure | Moderate and self-inflicted | The declined-technology list with explicit triggers (§15.11) |

---

## 22. Extensibility without implementation

### 22.1 Options and crypto (POD-6, D18)

| Requirement | Joint provided in v0.1 | Cost if omitted |
| --- | --- | --- |
| Additional instrument classes | `instrument_class` is an open set, not a two-value constraint; class-specific attributes live in a per-class extension rather than in the core instrument row | Schema migration plus every query that assumes equity/ETF |
| Contract-bearing instruments (options) | Instrument identity is a surrogate id; identity strategy is type + venue + symbol + class-specific terms (PRD D18 proposal); the fact model keys on instrument id only | Rewrite of the identifier scheme (R13) |
| 24/7 markets (crypto) | Calendar is a venue property with a reserved `continuous` type (§17.3) | Session logic exceptions scattered through ingest, staleness and horizon arithmetic |
| Holding subtypes | Holdings reference instrument id and quantity with a reserved subtype discriminator; long-only is an application rule, not a schema limit | Portfolio table replacement, which NFR-15 forbids |
| Currency | Currency stored explicitly despite USD-only (POD-2) | A migration touching every money column |

None of this is user-facing and none of it is code: it is the shape the v0.1 tables must take when they are eventually written.

### 22.2 Paper trading

Reserved `papertrading` schema; consumes typed Decisions or explicit user orders (never research prose); needs a cash ledger and fill model it will own entirely; reuses corporate actions, instruments and market data already stored — which is only true because §17.4 ingests actions in v0.1. Nothing else in v0.1 changes.

### 22.3 Broker integration

Not committed (POD-11, F-21). The architecture reserves a boundary and states one control now: **broker credentials, when they exist, are a separate security domain** — separate storage with envelope encryption, separate service extraction (§20.3 rank 4), separate audit trail, and per-user consent. v0.1 stores no broker fields, no sandbox keys and shows no connect affordance (AC-23).

---

## 23. Decisions requiring human approval

Signature required before implementation begins. "Reversibility" is the cost of changing course later.

| ID | Decision | Recommendation | Reversibility | Gated by |
| --- | --- | --- | --- | --- |
| AD-01 | Uphold ADR-001's modular monolith with CI-enforced module boundaries and schema-per-module | **Approve**; promote ADR-001 from Proposed to Accepted with the §4/§5 clarification | Easy to add boundaries now, expensive later | — |
| AD-02 | Backend language and framework: Python 3.12 + FastAPI | **Approve** — driven by quant/ML colocation, not preference | Hard (rewrite) | — |
| AD-03 | Frontend: Next.js + TypeScript thin client, second deployable | **Approve with review at beta exit**; server-rendered Python remains a legitimate cheaper path (CH-07) | Moderate; thin client limits the blast radius | — |
| AD-04 | Postgres-backed job queue; **no Redis in v0.1** | **Approve** — transactional enqueue is a correctness win, not just a saving; accept the smaller-ecosystem risk behind a narrow port | Easy (port swap) | Narrows ADR-001 (C-03) |
| AD-05 | Exact decimal for money and quantity; float64 for statistics; explicit currency despite USD-only | **Approve** | Hard (data migration) | — |
| AD-06 | Bitemporal, append-only vendor data with `observed_at` on every fact | **Approve** — the foundation of every reproducibility requirement | Very hard (rewrites ingest and all reads) | — |
| AD-07 | Unadjusted prices canonical; adjusted series derived and labelled by kind | **Approve** | Hard | — |
| AD-08 | **Effective-dated holdings with a change log in v0.1**, even though the product shows only "now" | **Approve** — cheap now, impossible to backfill; prerequisite for outcome scoring and paper-trading reconciliation | Very hard | Small v0.1 scope addition |
| AD-09 | Identity mechanism: email magic link (recommended) vs password vs hosted IdP | **Decide with PRD D9**; architecture is provider-agnostic behind the `identity` module | Easy | PRD D9 |
| AD-10 | Defer vector search; adopt pgvector only if a document corpus is admitted | **Approve** | Easy | PRD D7 |
| AD-11 | LLM provider selection **conditional on zero-retention / no-training contractual terms** | **Approve the constraint now**; provider choice with D17 | Easy behind the gateway | PRD D17 |
| AD-12 | Object storage: Cloudflare R2 (zero egress) behind an S3-compatible port | **Approve** | Easy | — |
| AD-13 | Defer Postgres RLS; rely on the repository tenancy guard plus denial tests in v0.1 | **Approve**, revisit when multiple write paths or engineers exist | Easy | — |
| AD-14 | Retention with **pinning**: anything cited by Evidence/Prediction/Decision is exempt from expiry | **Approve the pinning rule now**; window with D10 | Hard if data is already deleted | PRD D10 (C-09) |
| AD-15 | Railway, single region, no HA, documented restore drill before external users | **Approve** | Easy | — |
| AD-16 | No LLM agent framework; first-party thin gateway | **Approve** | Easy | — |
| AD-17 | **Ingest and store corporate actions in v0.1** while not applying them to user holdings | **Approve** — required for correct chart labelling, symbol continuity and any future backtest (C-05) | Very hard to reconstruct unrecorded history | Small v0.1 scope addition |
| AD-18 | **Retain delisted/renamed instruments and universe-membership history** while excluding them from search | **Approve** (C-06) | Very hard | Small v0.1 scope addition |
| AD-19 | Research generation is asynchronous and cached; instrument pages render structured data first with an explicit pending research state | **Approve** — resolves the NFR-10 vs LLM-latency conflict (C-08) | Easy | PRD UX implication |
| AD-20 | Multi-tenant data model from day one (tenancy column and guard everywhere) despite single-user product semantics | **Approve** — the schema shape is free now and expensive later (CH-03) | Hard | — |
| AD-21 | Defer Timescale/analytics warehouse; use Parquet + DuckDB from the worker when backtest scale demands it | **Approve** | Easy | — |
| AD-22 | Universe scope for ingestion drives storage and licensing cost | **Decide with PRD D4** before the first backfill | Moderate | PRD D4 |
| AD-23 | Data cadence: recommend **EOD-only** for v0.1 rather than delayed intraday | **Decide with PRD D3**; EOD is materially simpler and cheaper (CH-04) | Moderate | PRD D3 |
| AD-24 | Numeric-grounding validation failures are treated as severity-1 correctness defects that block release | **Approve** | Easy | — |

---

## 24. Challenged assumptions

Per the brief, these are challenges to existing documents and to this one, with recommendations rather than unilateral changes.

| ID | Assumption challenged | Challenge | Recommendation |
| --- | --- | --- | --- |
| CH-01 | ADR-001's Redis usage | Redis adds a component, a failure mode and a bill, and still requires an outbox table for transactional enqueue. At v0.1 volumes Postgres queueing is strictly better | Narrow ADR-001: Redis deferred with the stage-2 triggers in §20.2 (AD-04, C-03) |
| CH-02 | ADR-001's domain list | It mixes containers (web, API, workers) with capabilities (quant, ML, research) and omits every product domain in PRD §20. As written, it invites the microservice-shaped repository layout that already exists (C-01) | Amend ADR-001 to distinguish containers (§3) from domain modules (§5) |
| CH-03 | PRD §6.1 "single-user accounts" | Single-user *product semantics* is a scope decision; single-tenant *data shape* is an architectural mistake. Tenancy columns and guards cost nothing now and are a painful migration later | Keep POD-3 product behaviour; require multi-tenant data shape (AD-20) |
| CH-04 | PRD A7 "delayed **or** EOD is acceptable" | "Delayed intraday" is meaningfully more expensive and more complex than EOD: session-aware staleness, intraday cache invalidation, higher vendor tiers, more storage — for a product that emits no signals and no predictions | Recommend **EOD-only** for v0.1 and treat intraday as a later decision (AD-23, PRD D3) |
| CH-05 | PRD FR-18 (no automatic corporate actions) | Correct as *product behaviour*, but the PRD is silent on whether actions are **stored**. Not storing them breaks chart labelling (FR-10), orphans references on a reticker, and makes future backtests impossible on unrecorded history | Ingest and store; do not auto-apply to holdings (AD-17, C-05) |
| CH-06 | PRD F-10/F-11 without D7 | If D7 limits the corpus to prices and fundamentals, "AI research summarisation" has almost nothing to summarise, Evidence degenerates to structured-data provenance, and no vector search is needed. The architecture handles both, but the *product* value of F-10 is contingent | Close D7 before the research module is built; if the corpus is structured-only, restate F-10's value honestly |
| CH-07 | This document's own frontend choice | A second deployable for a beta with a handful of users is a real cost in money and attention; a server-rendered Python UI would be cheaper and single-language | Approve Next.js but keep the client logic-free and review at beta exit (AD-03) |
| CH-08 | `AGENTS.md` 9 "every recommendation must eventually have an outcome" | This requires a scheduler, a scoring method registry and a void-with-reason path. Building them at the Decision stage would be late — Predictions need them first | Reserve the outcome-scoring job class and schedule-at-issuance rule now (§16.8, §16.10) |
| CH-09 | PRD D17 "minimise / never send cost basis (proposed)" as a policy | A policy is not a control. Field-level classification with a hard denylist in the egress filter is | Adopt the technical boundary in §19.6/§19.7 regardless of how D17's consent copy lands |
| CH-10 | PRD NFR-7 (best-effort availability) | Correctly modest about uptime, but modest uptime is not modest durability. Data loss is not covered by NFR-7 | Require a documented, executed restore drill before the first external beta user (AD-15) |
| CH-11 | The implicit assumption that reproducibility covers AI output | LLM generation is not reproducible across time or provider versions. Only inputs and recorded outputs are | State the limit explicitly in provenance UI (§16.11); do not promise regeneration fidelity |
| CH-12 | PRD §6.7 "raw vendor payloads are preserved" as a storage note | It is also a licensing question: some vendor contracts constrain retention and derived-data redistribution | Confirm retention rights during the D3 negotiation, not after |

---

## 25. Conflict register

Conflicts between this architecture and existing documents, or internal to the existing documents. **Not silently resolved.** Each carries a recommendation for human decision.

| ID | Conflict | Severity | Recommendation |
| --- | --- | --- | --- |
| **C-01** | The repository already contains `services/api`, `services/ml`, `services/quant`, `services/research`, `services/worker`, `apps/web` and `packages/*` — a layout that reads as multiple deployable services and contradicts ADR-001's modular monolith. (Additionally, `.gitignore` is Python-only while `apps/web` implies a JS toolchain.) | **High** — layout shapes behaviour; developers and AI agents will follow the directories | Adopt one Python application package containing the domain modules, with `apps/web` as the only separate build. Either restructure `services/*` into modules of that package or document explicitly that these are module directories inside a single deployable. **Requires approval; this document does not modify files outside `docs/architecture/`.** |
| **C-02** | ADR-001 calls "Web application, API, Background workers, Quantitative engine, ML engine, Research/AI engine" *domains*; PRD §20 defines a different, product-level domain set | Medium — vocabulary drift produces boundary drift | Amend ADR-001 to separate containers (§3) from domain modules (§5) and reference PRD §20 as the domain authority (CH-02) |
| **C-03** | ADR-001 anticipates Redis for caching and job coordination; this document defers Redis | Low — ADR-001 says "may", so this is a narrowing | Record the deferral and the stage-2 reintroduction triggers in ADR-001 (AD-04) |
| **C-04** | PRD §6.1 single-user accounts vs the requirement that this architecture scale to SaaS | Medium | Multi-tenant data shape, single-user product semantics (AD-20, CH-03) |
| **C-05** | PRD FR-18 says v0.1 does not apply corporate actions; `AGENTS.md` requires backtests to account for them and FR-10 requires a labelled adjustment policy. Silence on **storage** is the conflict | **High** — unrecorded history cannot be recovered | Ingest and store corporate actions in v0.1; do not auto-apply to holdings; keep the product behaviour in FR-18 unchanged (AD-17) |
| **C-06** | PRD A6 puts delisted/OTC out of scope; `AGENTS.md` forbids survivorship bias | **High** — same irrecoverability | Exclude from search and the tradeable universe; retain instruments and membership history in the data layer (AD-18) |
| **C-07** | POD-6/NFR-15 require options and crypto extensibility, while an exchange-calendar-mandatory session model assumes discrete sessions | Medium | Calendar as a venue property with a reserved `continuous` type; class-specific contract terms in an extension rather than the core row (§17.3, §22.1) |
| **C-08** | PRD NFR-10 ("usable within a few seconds") vs realistic LLM generation latency of tens of seconds | Medium — affects UX copy and acceptance testing | Research is asynchronous and cached; structured content renders immediately with an explicit pending state per lens. **The PRD should state this**, since it changes the expected J6 experience (AD-19) |
| **C-09** | PRD D10 contemplates a rolling retention window; `AGENTS.md` 8 requires predictions traceable to their inputs | **High** if a rolling window is chosen | Retention must pin anything cited by Evidence/Prediction/Decision; expiry jobs refuse to delete pinned objects (AD-14) |
| **C-10** | PRD A7 permits delayed data while FR-11 forbids presenting it as live; naive time-based caching would blur this | Low | Cache keys and TTLs derive from data as-of and session state, never wall clock (§12, §17.7) |
| **C-11** | PRD F-10 depends on D7, which is open; the research module cannot be specified without it | Medium — a scheduling conflict rather than a design one | Close D7 before the research module's requirements are written (CH-06) |
| **C-12** | `AGENTS.md` requires human approval for important architectural decisions; the PRD's approval checklist is incomplete (§21 unchecked items) | Procedural | Do not begin implementation until §23 here and the PRD §21 remainder are signed |

---

## 26. Product decisions still blocking architecture

What is pre-committed regardless, and what genuinely waits.

| PRD decision | Blocks | Pre-committed regardless | Fallback if deferred |
| --- | --- | --- | --- |
| D3 vendor + cadence | Ingest adapters, storage volume, cost model, staleness semantics | Bitemporal fact model, adapter port, freshness monitoring | Build against one adapter with recorded fixtures; recommend EOD (AD-23) |
| D4 universe cutoff | Backfill size, storage, licence, search behaviour | Universe-membership history, unsupported-symbol states | Start with a small named subset; membership history makes expansion additive |
| D7 AI corpus | Retrieval layer shape, vector search, licensing, Evidence richness | Retrieval port, bundle digesting, citation validators | Structured-only retrieval; no embeddings (AD-10) |
| D9 identity | Auth implementation | Server-side sessions, internal user id, `identity` module boundary | Email magic link (AD-09) |
| D10 retention | Storage cost, expiry jobs | The pinning rule (AD-14) | Retain everything for the beta |
| D17 LLM boundaries | Egress filter configuration, consent copy | Classification model, hard denylist on cost basis, bundle recording | Public data only in prompts |
| D18 identifier strategy | Instrument identity | Surrogate ids, open class set, symbol history, venue model | Equity/ETF ships; joints preserved (§22.1) |
| D5 cash, D6 cost basis | Snapshot maths and labels | Kernel functions are parameterised over the priced subset; cost is optional | Optional average cost, no cash row |
| D8 alerting, D11 benchmark, D13 metrics, D14 framing | Later surfaces | Nothing structural | Out of v0.1 |

---

## 27. What this document does not authorise

- Any implementation before §23 approval and the PRD §21 remainder.
- Any file change outside `docs/architecture/` — including the repository restructuring recommended in C-01, the ADR-001 amendments in C-02/C-03, and the PRD updates implied by C-05, C-06, C-08 and C-09.
- Any user-facing Prediction, Decision, Market Context, paper trade, broker connection, options or crypto surface (PRD §8, AC-23/24/25).
- Any LLM-authored number reaching a user, any LLM write path into a domain table, or any relaxation of a validator to make output presentable.
- Any claim of certainty about future market movements (`AGENTS.md` core principle).

---

## Appendix A — module boundary matrix

Rows are consumers, columns are providers. `✔` = may call the provider's published interface. Blank = forbidden. Future-only modules are shown for completeness.

| Consumer ↓ / Provider → | identity | instruments | marketdata | fundamentals | portfolio | watchlists | research | evidence | risk | quant* | ml* | predictions* | decisions* | papertrading* |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| identity | — | | | | | | | | | | | | | |
| instruments | | — | | | | | | | | | | | | |
| marketdata | | ✔ | — | | | | | | | | | | | |
| fundamentals | | ✔ | | — | | | | | | | | | | |
| portfolio | ✔ | ✔ | | | — | | | | | | | | | |
| watchlists | ✔ | ✔ | | | | — | | | | | | | | |
| research | ✔ | ✔ | ✔ | ✔ | | | — | ✔ | | ✔ | | | | |
| evidence | | ✔ | | | | | | — | | | | | | |
| risk | ✔ | ✔ | ✔ | | ✔ | | | | — | | | | | |
| quant* | | ✔ | ✔ | ✔ | | | | ✔ | | — | | | | |
| ml* | | ✔ | ✔ | ✔ | | | | | | ✔ | — | | | |
| predictions* | | ✔ | | | | | | ✔ | | ✔ | ✔ | — | | |
| decisions* | ✔ | ✔ | | | ✔ | | | ✔ | ✔ | ✔ | | ✔ | — | |
| papertrading* | ✔ | ✔ | ✔ | | ✔ | | | | ✔ | | | | ✔ | — |

`*` future-ready only; no code in v0.1. `macro*` (a tier-1 provider consumed by `quant*`) and `broker*` (a tier-6 consumer of `papertrading*`) are omitted from the grid for width; their rules are in §5.1.

Note that no module consumes `research`, and `evidence` consumes almost nothing — both by design (§5.1).

## Appendix B — glossary

| Term | Meaning in Atlas |
| --- | --- |
| `event_time` | When a market fact occurred |
| `as_of` / `effective_from` | The date from which a fact applies |
| `observed_at` | When Atlas learned a fact; the axis that prevents look-ahead |
| Vintage | One observed version of a fact; revisions create new vintages |
| Point-in-time gate | The repository layer that refuses rows with `observed_at > as_of` |
| Calculation kernel | Layer 1: pure deterministic numeric functions; the numeric authority |
| Context bundle | The typed, sourced, digested input set sent to an LLM |
| Artifact | A recorded AI generation with prompt version, model, bundle, output and validation verdict |
| Evidence | An addressable, sourced, as-of claim; citable by future objects |
| Pinning | Retention exemption for anything cited by Evidence, Prediction or Decision |
| Extraction trigger | The measured condition that would justify splitting a module out of the monolith |
