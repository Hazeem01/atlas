# SEC / Structured Research-Data Foundation — Architecture Assessment

**Status:** Assessment only. **No ingestion implemented. No external source contacted. No migration created.**

**Date:** 2026-08-28 (initial) · **Re-verified:** 2026-09-11 against current codebase

**Related:** `docs/decisions/PRODUCT-OWNER-DECISIONS.md` (D7), `docs/engineering/D18-SCHEMA-IMPACT.md`, `docs/engineering/STAGE-13-PREFLIGHT.md` §C6, `docs/engineering/STAGE-12.1-ACCEPTANCE-CLEANUP.md` (D-05 / NFR-13), `docs/engineering/IMPLEMENTATION-PLAN-v0.1.md`

Scope: vendor-independent research-data ingestion boundary (SEC filings and
structured fundamental data) layered onto the existing Stage 8
Research/Evidence implementation.

This is **not** Stage 13 market-data provider integration. Stage 13 remains
pending commercial vendor selection and is out of scope here.

---

## 0. Scope separation used throughout

This document deliberately keeps four things apart. Conflating them is the
main architectural risk in this area.

| Concern | Status here |
| --- | --- |
| **SEC filings** — public disclosure documents, primary source, no licensing gate | assessed; recommended first ingestion boundary |
| **Structured fundamental data** — derived/normalised financial line items, may come from SEC XBRL *or* a commercial vendor | assessed; boundary specified, source deliberately undecided |
| **Market data (quotes / price history)** — Stage 13 | **out of scope.** Remains blocked on commercial vendor selection |
| **News** — excluded by D7 unless separately approved | **out of scope.** Not designed for, not stubbed |

Explicit non-actions taken while producing this document: no SEC or EDGAR
endpoint was contacted, no filing was downloaded, no credential or provider
was added, no ingestion code was written, no migration was created, no
product decision was closed, no PRD or ADR was modified, and Stage 13 was
not started.

Two closed decisions are treated as fixed inputs and are **not** reopened:

- **D7 (CLOSED)** — Atlas v0.1 research corpus is structured market/fundamental
  data plus SEC filings. News excluded.
- **D-05 / NFR-13 (CLOSED)** — the `source_published_at <= captured_at`
  look-ahead invariant is enforced and must remain enforced.

---

# A. Current architecture (as implemented)

Everything in this part is present in the codebase today. Nothing here is a
proposal.

## A1. Research module boundary

`backend/atlas/modules/research/ports.py` defines two `Protocol`s and imports
no vendor code:

- `ResearchProvider` — `generate(context: ResearchContext) -> ResearchProviderResult`
  and `health() -> ResearchProviderHealth`. Its contract states it must not
  invent sources and must not receive holdings or private notes.
- `ResearchRepository` — artifact lifecycle: `create_pending`, `mark_ready`,
  `mark_rejected`, `mark_failed`, lens reads, `list_evidence_for_artifact`.

Domain models (`modules/research/domain/models.py`) are frozen dataclasses.
The relevant ones for this assessment:

- `ResearchSourceMaterial(source, source_type, excerpt, source_url, source_published_at)`
  — what a source contributes *into* the pipeline.
- `ProposedEvidence(source, source_type, claim_excerpt, source_url, source_published_at)`
  — what a provider proposes *as* Evidence.
- `ResearchArtifactRecord` — carries the provenance quartet
  `model_version`, `prompt_version`, `input_digest`, `generated_at`.

**Critical observation for this assessment:** the only source locator in the
entire model is `source_url`, a single nullable string. There is no document
identity, no source-document primary key, no section/page locator, and no
issuer field. D7 (`docs/decisions/PRODUCT-OWNER-DECISIONS.md:215`) requires
filing ingestion to record source identity *and* a locator comprising
document id plus section/page. **That requirement is currently unmet by the
data model.** This is the single largest gap.

## A2. Research service and pipeline

`application/research_service.py` (`ResearchService`) is the request-side
entry point: it checks provider health, resolves the instrument, refuses
concurrent generation for the same lens (`GenerationInProgressError`),
creates a PENDING artifact, and enqueues a job with idempotency key
`research.generate:{artifact_id}`.

`application/research_pipeline.py` (`ResearchPipeline.process_job`) is the
worker-side execution:

1. Rejects a job whose `job_class` is not `research.generate`.
2. Re-derives instrument and horizon from the **persisted artifact**, not from
   the job payload — payload data is not trusted for identity.
3. Terminal artifact states (READY/REJECTED/FAILED) short-circuit to
   `mark_succeeded` — this is the idempotent-retry guard.
4. Loads sources from the fixture corpus; empty corpus →
   `mark_failed({"reason": "sources_unavailable"})`.
5. `assert_safe_research_egress(context)` before the provider is called.
6. Provider call → deterministic `validate_research_output`.
7. **Temporal gate over the whole Evidence set before any row is written.**
8. Evidence rows inserted, then `mark_ready(..., evidence_ids=...)`.

Two properties matter for future ingestion:

- **Failure-class separation already exists.** `ResearchProviderUnavailableError`
  is caught distinctly from a generic `Exception`, and the artifact records a
  distinct `reason` (`provider_unavailable` vs `pipeline_error` vs
  `sources_unavailable`). Raw exception text is never persisted.
- **No partial Evidence on temporal failure.** The set is validated in full
  before the first insert, so a rejected artifact has zero Evidence rows.

Transaction boundary: neither the service nor the pipeline commits.
Repositories only `flush()`. The API commits in `api/deps.py::get_db`; the
worker commits in `worker.py::run_worker` after `process_one`. One worker
iteration is therefore one transaction covering Evidence inserts, artifact
update, join rows, and the job status transition.

**Retries are currently unreachable from research.** Every
`jobs.mark_failed` call in the pipeline passes `retry=False`.

## A3. Evidence domain and temporal validation

`modules/evidence/domain/models.py::EvidenceRecord` fields: `id`, `source`,
`source_type`, `source_url`, `source_published_at`, `captured_at`,
`instrument_id`, `horizon`, `claim_excerpt`, `generated_artifact_id`,
`model_version`, `prompt_version`, `integrity_hash`, `created_at`.

`modules/evidence/domain/temporal.py` is the enforced invariant, verified
against source. `validate_source_timestamps` decides in this exact order:

1. `captured_at is None` → `capture_timestamp_missing`
2. not a `datetime` → `capture_timestamp_malformed` (a bare `date` is
   rejected: it cannot be ordered against an instant without inventing a
   time of day)
3. naive → `capture_timestamp_not_timezone_aware`
4. `source_published_at is None` → **permitted**, returns
   `provenance_complete=False`, `source_published_at` stays `NULL`.
   `captured_at` is never substituted.
5. not a `datetime` → `source_published_at_malformed`
6. naive → `source_published_at_not_timezone_aware`
7. `published.astimezone(UTC) > captured.astimezone(UTC)` →
   `source_published_after_capture` (equality permitted, comparison in UTC)

Reason codes are a closed frozenset (`EVIDENCE_TEMPORAL_REASONS`) and carry
no provider payload text, so they are safe to persist and surface.

## A4. Evidence persistence

`infrastructure/evidence/sqlalchemy_repository.py::SqlAlchemyEvidenceRepository.create`
calls `validate_source_timestamps` **first**, documented in-source as the
"NFR-13 choke point". Any future ingester that writes Evidence through this
repository is therefore temporally validated even if it bypasses
`ResearchPipeline`. This is the most important existing property for the
proposed boundary: **it means an SEC ingester cannot introduce look-ahead
bias through the normal write path.**

`integrity_hash` defaults to `sha256(f"{claim_excerpt}|{source_url or ''}")`.

`get_for_user` resolves visibility **only** through
`Evidence.generated_artifact_id → ResearchArtifact.user_id`. Evidence with a
`NULL` artifact id is never exposed by the API. This has a direct consequence
for ingestion, discussed in §B7: **ingested source records are not
user-owned and must not be modelled as user-visible Evidence rows on their
own.**

The `EvidenceRepository` port has no update and no delete. Evidence is
append-only by interface.

## A5. ResearchArtifact model and artifact/evidence relationship

`research.research_artifacts`: `id` PK; `instrument_id` FK →
`instruments.instruments.id` `ON DELETE RESTRICT`; `horizon` (CHECK
SHORT/MEDIUM/LONG); `status` (CHECK PENDING/READY/REJECTED/FAILED); `body`;
`model_version`; `prompt_version`; `input_digest`; `validation_errors` JSONB;
`generated_at`; `user_id` FK `ON DELETE SET NULL`; timestamps. No unique
constraint on `(user_id, instrument_id, horizon)` — "latest" is a query.

`research.research_artifact_evidence`: composite PK
`(research_artifact_id, evidence_id)`, both FKs `ON DELETE CASCADE`. No
timestamps, no ordering column.

`evidence.evidence`: as listed in A3, plus a CHECK on `horizon`. Two gaps
relevant here: **`source_type` is unconstrained `TEXT` with no vocabulary
CHECK**, and there is **no unique constraint on `integrity_hash`**, so
duplicate Evidence can be inserted. There is also no DB-level CHECK for
`source_published_at <= captured_at` — the invariant is application-only.

The `>= 1 Evidence` rule for READY artifacts is enforced in code
(`mark_ready` raises `ValueError` on an empty `evidence_ids`), not by a
constraint.

## A6. Postgres job queue

`jobs.jobs`: `id`, `job_class`, `payload` JSONB, `status` (CHECK
PENDING/RUNNING/SUCCEEDED/FAILED/DEAD), `idempotency_key` UNIQUE nullable,
`attempts`, `available_at`, `locked_at`, `last_error`, timestamps. Index
`(status, available_at)`.

`PostgresJobQueue`:

- `enqueue` resolves the idempotency key first, then inserts inside
  `begin_nested()` so an `IntegrityError` on the unique key is caught and
  re-resolved to the existing row — safe under concurrency.
- `claim_next` uses `FOR UPDATE SKIP LOCKED LIMIT 1` over `status='PENDING'
  AND available_at <= now`, then flips to `RUNNING` and increments `attempts`.
  Attempts increment on **claim**, not on failure.
- `mark_failed(..., retry, available_at, max_attempts=3)` → PENDING when
  retrying under the cap, `DEAD` at/over the cap, else `FAILED`. **No backoff
  is computed by the queue.** `available_at` is optional and defaults to
  `utc_now()` (immediate retry); meaningful exponential backoff still requires
  the caller to supply a future `available_at`.

Two operational gaps: `research.generate` is the only job class defined, and
**there is no lock expiry or reaper** — a job left `RUNNING` by a crashed
worker is never reclaimed, because `claim_next` only considers `PENDING`.

## A7. Fixture corpus and provider

`infrastructure/research/fixture_corpus.py` — `FIXTURE_CORPUS_SOURCE =
"fixture-research-dev"`. Four symbols (AAPL, MSFT, SPY, VTI), 14 snippets,
`source_url` values all `fixture://...`, `source_type` values
`STRUCTURED_FIELD`, `VENDOR_QUOTE`, `VENDOR_FUNDAMENTAL`.

Critically, **`_AS_OF` is a single frozen timestamp shared by every
snippet**, so the temporal gate is never meaningfully exercised by corpus
data. Real filings have genuine, varied publication timestamps; this is a
test-coverage gap the ingestion boundary must close (§I).

`FixtureResearchProvider` derives each `claim_excerpt` as a prefix of the
supplied excerpt so it satisfies the substring containment check in
`validate_research_output`, and computes `input_digest` as a sha256 over
canonical JSON of instrument id, horizon, symbol, all sources and price.

## A8. Provenance fields that exist today

| Level | Fields |
| --- | --- |
| Artifact | `model_version`, `prompt_version`, `input_digest`, `generated_at` |
| Evidence | `source`, `source_type`, `source_url`, `source_published_at`, `captured_at`, `integrity_hash`, `model_version`, `prompt_version` |

Absent at every level: source-document identity, issuer identity, filing
form/type, filing period, section/page locator, raw-document reference,
ingestion run identity, amendment/restatement lineage.

## A9. Research API and frontend lenses

API: `GET /api/v1/research/{id_or_symbol}` (single lens or all lenses),
`POST /api/v1/research/{id_or_symbol}/generate` (202, rate-limited before any
work), `GET /api/v1/research/artifacts/{id}/evidence`, and
`GET /api/v1/evidence/{id}`. Every route resolves ownership from
`principal.user_id`, never from the path. `EvidenceSummaryResponse` omits
`integrity_hash` and `generated_artifact_id`; the single-Evidence response
includes both.

Frontend: `apps/web/lib/api/research.ts` (typed client),
`apps/web/lib/research/display.ts` (horizon definitions, status labels, a
prohibited-language subset), `apps/web/lib/framing.ts`. The only real
consumer is `apps/web/app/instruments/[symbol]/page.tsx`, which suppresses
the body unless `lens.body && lens.evidence_ids.length > 0` and refuses to
render provenance when the evidence list is empty.

**Implication:** the API client types `source`, `source_type`, `source_url`,
`source_published_at`, `captured_at` and `claim_excerpt`. The instrument-page
provenance UI currently renders `source`, `source_type`, `source_published_at`,
`captured_at` and `claim_excerpt` — **`source_url` is typed but not rendered**.
Any new filing metadata Atlas wants a user to see (form type, period,
accession) requires both a schema change and a coordinated API/UI change. It
is not free.

## A10. Instrument identity as implemented

`instruments.instruments`: `id` UUID PK (`gen_random_uuid()`), `symbol` TEXT
with `UniqueConstraint("symbol")` and CHECK `symbol = upper(symbol)`, `name`,
`instrument_type` (open TEXT), `exchange` (nullable free text), `currency`
CHAR(3) CHECK `= 'USD'`, `is_active`, `profile_json`.

Every referencing table uses the instrument UUID; no table denormalises
`symbol`. `InstrumentIngestionRecord` is a separate type from
`InstrumentRecord` specifically so an ingestion payload cannot assert
identity, and `InstrumentService.ingest(..., allow_create=False)` fails closed
on an unknown symbol. Stage 13 pre-implementation remediation further
hardened this path: renames require an explicit canonical id and ambiguous
updates are quarantined rather than silently creating a second instrument.

**There is no issuer, CIK, LEI, or provider-identifier table anywhere.**
`docs/engineering/D18-SCHEMA-IMPACT.md` proposes
`instruments.instrument_provider_identifiers` and `venue_mic`; neither is
implemented. That assessment and this one are complementary: D18 covers
instrument↔provider mapping; this document covers issuer↔instrument linking
for filings. Neither authorises a migration.

Two structural weaknesses that this assessment must design around rather
than fix: `symbol` is globally unique with **no venue in the key**, and
`exchange` plays no part in uniqueness.

## A11. Rate limiting, caching, freshness

`api/rate_limits.py::enforce_user_rate_limit` is a per-user, per-action
limiter backed by `InMemoryRateLimiter` — **process-local, does not survive
restart or span replicas.** Research generate defaults to 10 attempts / 60s.

`RequestSizeLimitMiddleware` caps request bodies (default 1 MiB).

The only cache in the system is a read-through quote cache over
`market_data.market_quotes`, TTL default `0` (disabled). **There is no
caching of research artifacts or Evidence, and no outbound HTTP client,
outbound rate limiter, or outbound politeness control of any kind.**

`modules/market_data/domain/freshness.py` provides a cadence-aware freshness
policy (CURRENT/LAGGING/STALE/MISSING) — a useful precedent for filing
freshness, but it is market-data-specific and should not be reused directly.

## A12. Migrations

Two revisions, single head. `0001_stage1_baseline` is a deliberate no-op.
`0002_stage2_research_foundation` creates all nine schemas and all thirteen
tables and is the **current head**. Stage 8 added zero schema — everything it
needed already existed from Stage 2. **No migration `0003` exists**, and none
is created by this assessment.

## A13. SEC-specific code: none

Grep confirms zero code hits for `CIK`, `accession`, or `EDGAR`. All hits are
documentation. `docs/engineering/STAGE-13-PREFLIGHT.md` §C6 already states
plainly that nothing exists, notes that `evidence.source_type` is
unconstrained so a `SEC_FILING` value would insert without validation, and
recommends SEC ingestion be a **separate stage** from the market-data
adapter. This assessment agrees with that recommendation.

---

# B. Proposed boundary

## B1. Two distinct source boundaries, not one

The central recommendation of this assessment is that **SEC filings and
structured fundamental data are two different boundaries with different
contracts**, even when both happen to originate at the SEC.

| | SEC filing source | Structured fundamental source |
| --- | --- | --- |
| Unit | a document (one accession) | a set of typed line items for an issuer/period |
| Identity | accession number | (issuer, period, statement, concept, unit) |
| Publication time | genuine `filed_at` from the source | as-of/publication date of the reporting package |
| Raw preservation | mandatory — the document must be retained verbatim | mandatory — the source payload must be retained verbatim |
| Licensing | public domain, respectful-access obligation only | **undecided** — may be SEC XBRL or a commercial vendor |
| Corrections | amendments (`10-K/A`) as new documents | restatements as new values for a prior period |
| Feeds Evidence as | excerpt from a located section of a document | a stated figure with its source concept and period |

Collapsing these into one "research source" type would force one of them into
the wrong shape. In particular, a fundamental line item has no meaningful
"excerpt" and a filing has no meaningful "unit of measure".

Recommended ports, mirroring the existing `ResearchProvider` style — `Protocol`
in `modules/`, implementation in `infrastructure/`, no vendor import above
the infrastructure layer:

```
modules/filings/ports.py
    FilingSource(Protocol)
        list_filings(issuer_ref, since, form_types) -> tuple[FilingDescriptor, ...]
        fetch_document(FilingDescriptor) -> RawDocument
        health() -> SourceHealth

modules/fundamentals/ports.py
    FundamentalDataSource(Protocol)
        fetch_facts(issuer_ref, period_range) -> tuple[FundamentalFact, ...]
        health() -> SourceHealth
```

Both must be introduced with a fixture implementation first, exactly as
Stage 8 did with `FixtureResearchProvider`. **No real source is wired in
scope of this assessment.**

## B2. Source/document identity

Proposed table `research.source_documents` (schema choice discussed in §F).
One row per retrieved document, immutable after insert:

| Column | Notes |
| --- | --- |
| `id` UUID PK | **Atlas-owned surrogate. This is the id Evidence references.** |
| `source_system` TEXT | e.g. `SEC_EDGAR`. Constrained by CHECK vocabulary |
| `canonical_source_id` TEXT | the source's own identity — for SEC, the accession number |
| `form_type` TEXT | `10-K`, `10-Q`, `8-K`, `10-K/A`, … recorded verbatim from the source |
| `issuer_id` UUID FK | → `research.issuers.id` (§B4) |
| `period_start` DATE NULL / `period_end` DATE NULL | filing period; NULL when the form has none |
| `source_published_at` TIMESTAMPTZ NULL | the source's own filed/published instant. **Never synthesised** |
| `captured_at` TIMESTAMPTZ NOT NULL | when Atlas retrieved it |
| `source_url` TEXT | the canonical public locator |
| `raw_object_key` TEXT NULL | pointer to the retained raw document (§B6) |
| `raw_digest` TEXT | sha256 of the raw bytes |
| `ingestion_run_id` UUID NULL | which run produced this row |
| `created_at` | |

Identity rule: **`(source_system, canonical_source_id)` is UNIQUE.** That is
the idempotency key for filing ingestion (§E). The accession number is
recorded as a *source-scoped natural key*, never as a primary key and never
as an Atlas identifier used by any other table.

For structured fundamentals, a parallel `research.fundamental_facts` table
keyed by `(source_system, issuer_id, period_end, statement, concept, unit,
source_document_id)` — the source document being nullable when the
fundamental source is a vendor feed rather than a filing.

## B3. Filing metadata rules

`form_type`, `period_start`/`period_end`, and `source_published_at` are
recorded **exactly as the source states them**, or left `NULL`. Three
non-negotiables:

- A missing `source_published_at` stays `NULL`. `captured_at` is never
  substituted. This follows the existing `temporal.py` contract verbatim.
- A missing period stays `NULL`. It is not inferred from the filing date.
- An unrecognised `form_type` is recorded verbatim and the document is routed
  to malformed-source handling (§E3) rather than being coerced to a known
  form.

`captured_at` is set by Atlas at retrieval time, in UTC, timezone-aware.

## B4. Issuer identity, and its relationship to instrument identity

This is the highest-risk area and the rules are absolute.

Proposed `research.issuers`:

| Column | Notes |
| --- | --- |
| `id` UUID PK | Atlas-owned issuer surrogate |
| `source_system` TEXT | `SEC_EDGAR` |
| `source_issuer_id` TEXT | the CIK, stored as an opaque zero-padded string, **not an integer** |
| `name` TEXT | as stated by the source |
| `created_at` / `updated_at` | |

UNIQUE `(source_system, source_issuer_id)`.

Proposed link table `research.issuer_instrument_links`:

| Column | Notes |
| --- | --- |
| `issuer_id` UUID FK | → `research.issuers.id` |
| `instrument_id` UUID FK | → `instruments.instruments.id` `ON DELETE RESTRICT` |
| `link_status` TEXT | CHECK `PROPOSED` / `CONFIRMED` / `REJECTED` |
| `link_method` TEXT | how the link was proposed (e.g. `MANUAL`, `SEED`) |
| `effective_from` DATE NULL | left NULL in v0.1 — see below |
| `created_at` / `updated_at` | |

Rules, restating the constraints given for this work as design invariants:

1. **The Atlas instrument UUID remains canonical for instruments.** Nothing
   about issuer ingestion changes that.
2. **An SEC identifier must never become an Atlas instrument primary key**,
   and must never appear as a column on `instruments.instruments`.
3. **Ticker is not issuer identity.** No link may be created by string-matching
   a ticker alone. A ticker match may at most produce a `PROPOSED` link.
4. **Issuer identity is a separate table from instrument identity**, joined by
   an explicit many-to-many link, because one issuer can have several listed
   instruments and an instrument's issuer can change over time.
5. **No silent merging.** A `PROPOSED` link is never treated as `CONFIRMED`.
   Promotion to `CONFIRMED` requires an explicit authorised action, and the
   set of acceptable promotion methods is an open decision (§K).
6. **The full corporate-actions / ticker-history problem is explicitly not
   solved here.** `effective_from` exists as a column so a future stage can
   populate it without a second migration, but v0.1 leaves it `NULL` and
   treats links as current-only. A filing whose issuer has no `CONFIRMED`
   link is ingested and retained with `instrument_id` unresolved; it simply
   does not surface in an instrument-scoped lens.

Consequence for the research pipeline: source selection for an instrument
becomes "documents whose issuer has a `CONFIRMED` link to this instrument
UUID", never "documents whose ticker matches".

## B5. Parsed / structured representation

Recommended: **two layers, never one.**

- Raw layer — the retrieved bytes, retained verbatim and immutable, with a
  digest. This satisfies the "preserve raw financial data" principle and makes
  reparsing possible without re-fetching.
- Parsed layer — `research.source_document_sections` (id, `source_document_id`
  FK, `section_ref`, `ordinal`, `text`, `parser_version`) for filings, and
  `research.fundamental_facts` for structured data.

`parser_version` is mandatory on every parsed row. A parser change produces
new parsed rows against the same raw document; it never mutates existing
ones. This is what makes the "document id + section/page locator" required by
D7 expressible: a locator becomes
`(source_document_id, section_ref, parser_version)`.

Parsing must be deterministic and must not involve an LLM. **No
LLM-generated fact may become source evidence** — the parsed layer is
mechanical extraction only.

## B6. Raw-document storage requirements

Requirements, stated without choosing a technology (that choice is an open
decision, §K):

- Immutable, content-addressed by sha256 of the raw bytes.
- Retained independently of the parsed layer, so reparsing never needs a
  re-fetch.
- Referenced from `source_documents` by an opaque key, never by a
  filesystem-absolute path.
- Not stored in Postgres as a large object or `bytea` column in v0.1. A 10-K
  is megabytes; the existing 1 MiB request-body cap and the current schema
  conventions both argue against it.
- No credentials in code or logs, per the security rules.

## B7. How the boundary feeds ResearchArtifact / Evidence

The recommended flow keeps Evidence exactly where it is — first-class, and
still written through the existing choke point.

```
FilingSource / FundamentalDataSource   (infrastructure, fixture first)
        │  raw document / raw facts
        ▼
IngestionService  →  raw store  +  source_documents  +  sections / facts
        │            (idempotent on (source_system, canonical_source_id))
        │
        │  no Evidence is written at ingestion time
        ▼
ResearchPipeline (unchanged in shape)
        │  source selection: CONFIRMED issuer links → source_documents → sections
        ▼
ResearchSourceMaterial  (now carrying source_document_id + section_ref)
        ▼
ResearchProvider.generate → validate_research_output
        ▼
temporal gate over the whole Evidence set   (unchanged)
        ▼
EvidenceRepository.create  → evidence rows, now with source_document_id
        ▼
mark_ready(artifact, evidence_ids)
```

Two deliberate decisions in that flow:

- **Ingestion does not create Evidence.** Evidence is a claim used in an
  artifact, owned transitively by a user through
  `generated_artifact_id`. Ingested documents are corpus, not Evidence. This
  respects the existing `get_for_user` visibility model (A4), which would
  otherwise make orphan Evidence permanently invisible while still occupying
  the table.
- **Evidence gains a `source_document_id` FK** so provenance resolves from a
  rendered claim back to a specific located section of a specific retained
  raw document. `source_url` remains, but stops being the only locator.

`source_published_at` on Evidence must be **copied from the source document's
recorded publication timestamp**, not from the ingestion time and not from
the artifact's `generated_at`. Where the document's timestamp is `NULL`, the
Evidence timestamp is `NULL` and `provenance_complete` is `False`.

---

# C. Proposed data flow (narrative)

1. An authorised trigger (scheduled or manual — not user-facing in v0.1)
   enqueues `filings.discover` for an issuer with a `since` watermark.
2. The discovery job asks `FilingSource.list_filings` and, for each descriptor
   not already present under `(source_system, canonical_source_id)`, enqueues
   `filings.fetch` with idempotency key
   `filings.fetch:{source_system}:{canonical_source_id}`.
3. The fetch job retrieves the document, writes raw bytes to the raw store,
   and inserts the `source_documents` row in one transaction. A conflict on
   the unique key means another worker already did it: the job succeeds
   without writing.
4. `filings.parse` produces `source_document_sections` at the current
   `parser_version`, idempotent on
   `(source_document_id, section_ref, parser_version)`.
5. Nothing user-visible has happened yet. Research generation continues to be
   user-initiated and unchanged, except that its source selection now reads
   the ingested corpus instead of the fixture corpus.

Structured fundamentals follow the same shape with `fundamentals.sync` /
`fundamentals.parse` and their own idempotency keys.

---

# D. Provenance model

| Layer | Provenance carried |
| --- | --- |
| Raw document | `raw_digest`, `captured_at`, `source_url`, `ingestion_run_id` |
| Source document | `source_system`, `canonical_source_id`, `form_type`, `issuer_id`, period, `source_published_at`, `captured_at` |
| Parsed section / fact | `source_document_id`, `section_ref`, `parser_version` |
| Evidence | existing fields **plus** `source_document_id` and section locator |
| Artifact | existing `model_version`, `prompt_version`, `input_digest`, `generated_at` |

Every rendered claim must be traceable, without ambiguity, to: a retained raw
document, a deterministic parser version, a publication timestamp stated by
the source, and a capture timestamp. `input_digest` should be extended to
cover `source_document_id` and `parser_version` for every source used, so a
reparse produces a different digest.

---

# E. Job lifecycle, idempotency, failure semantics

## E1. Job classes

New classes to add to `modules/jobs/ports.py`: `filings.discover`,
`filings.fetch`, `filings.parse`, and (when a fundamental source is chosen)
`fundamentals.sync`, `fundamentals.parse`. The existing `jobs.jobs` table
needs no schema change to support them — `job_class` is free TEXT and the
unique `idempotency_key` is exactly the right mechanism.

Three queue gaps must be closed before ingestion runs unattended:

1. **A `RUNNING` reaper.** `claim_next` only considers `PENDING`, so a crashed
   worker's job is stranded forever. Ingestion is long-running and network-
   bound, which makes this far more likely than it is for research.
2. **Backoff computation.** `mark_failed` accepts optional `available_at` and
   defaults to immediate retry. Retryable network failures need explicit
   exponential backoff supplied by the ingestion caller.
3. **Actual use of `retry=True`.** Research never retries; ingestion must,
   for transient failures only.

## E2. Idempotency strategy

Layered, so no single layer is load-bearing:

- **Job layer** — deterministic `idempotency_key` per unit of work, relying on
  the existing `uq_jobs_idempotency_key` and the existing `begin_nested()`
  conflict-resolution in `enqueue`.
- **Storage layer** — UNIQUE `(source_system, canonical_source_id)` on
  `source_documents`; UNIQUE `(source_document_id, section_ref,
  parser_version)` on sections; a UNIQUE natural key on fundamental facts.
- **Content layer** — `raw_digest` allows detecting that a re-fetch returned
  identical bytes.

A re-run must be a no-op, not a duplicate. Re-ingestion of an already-present
document succeeds without writing and without touching `captured_at` — the
original capture instant is historical fact and must not be overwritten.

## E3. Malformed-source handling

Malformed data and source unavailability must remain distinguishable, exactly
as `provider_unavailable` and `pipeline_error` are distinguishable today.

| Class | Job outcome | Persisted |
| --- | --- | --- |
| Source unavailable (network, 5xx, throttled) | `retry=True` with backoff | reason code only |
| Malformed document / unparseable | `retry=False`, terminal | raw document **retained**, `source_documents` row marked with a parse-failure state, no sections written |
| Missing required metadata | `retry=False`, terminal | retained, flagged, **never invented** |
| Temporal violation | Evidence write refused | reason code from the closed `EVIDENCE_TEMPORAL_REASONS` set |

Never persist raw exception text or provider payloads into user-visible
fields — the pipeline's existing discipline on this point applies unchanged.
A malformed document is retained deliberately: discarding it would destroy
the raw financial data the principles require preserving.

## E4. Corrections, amendments, restatements

Two different problems, handled differently.

- **Amendments** (e.g. `10-K/A`) are *new documents* with their own accession
  number. They are ingested as new `source_documents` rows. A nullable
  `amends_source_document_id` self-FK records the lineage when the source
  states it. An amendment **never mutates** the amended document. Existing
  Evidence rows that cite the superseded document remain valid statements
  about what that document said — Evidence is append-only and is not
  rewritten.
- **Restatements** are *new values for a prior period* in the structured
  layer. `fundamental_facts` must therefore be append-only with the source
  document (or vendor as-of date) in the key, and "current value for period X"
  becomes a query ordered by the source's publication instant. **Overwriting a
  prior fact in place would create look-ahead bias**: a backtest would see a
  restated figure as if it had been known at the original filing date. This
  is the single most important modelling consequence in this document.

Whether Atlas surfaces "as originally reported" versus "as restated" to users
is a product decision (§K), not an engineering one.

## E5. Respectful source access, caching

Requirements for whenever a real SEC source is authorised — none implemented:

- A single outbound client with a configured, conservative request rate and
  serialised access, honouring the source's published access guidance.
- A descriptive identifying request header sourced from configuration, never
  hard-coded.
- Honour throttling responses as retryable-with-backoff, never as malformed.
- Conditional requests and a discovery watermark per issuer so re-runs do not
  re-fetch unchanged material.
- The raw store *is* the cache: a document already retained is never
  re-fetched for parsing.
- The existing `InMemoryRateLimiter` is **not suitable** for outbound
  politeness — it is process-local, so N workers would multiply the rate N
  times. Outbound rate limiting needs a shared mechanism or a strictly
  single-worker ingestion lane. Recommendation for v0.1: a single ingestion
  worker lane, which is simple and provably respectful.

---

# F. Schema impact and migration requirements

**No migration was created. Migration `0003` is not authorised and does not
exist.** The head remains `0002_stage2_research_foundation`.

When authorised, the changes below are what a first migration would contain.
They are additive and backwards-compatible: no existing column changes type,
and no existing row needs backfill.

New tables:

| Table | Purpose |
| --- | --- |
| `research.issuers` | SEC issuer identity, UNIQUE `(source_system, source_issuer_id)` |
| `research.issuer_instrument_links` | issuer ↔ instrument UUID, with `link_status` |
| `research.source_documents` | one row per retrieved document, UNIQUE `(source_system, canonical_source_id)` |
| `research.source_document_sections` | parsed layer, UNIQUE `(source_document_id, section_ref, parser_version)` |
| `research.fundamental_facts` | append-only structured line items |
| `research.ingestion_runs` | run identity, counts, outcome |

Altered tables:

| Change | Rationale |
| --- | --- |
| `evidence.evidence` + `source_document_id` UUID NULL FK `ON DELETE RESTRICT` | provenance to a located document. Nullable so existing rows stay valid |
| `evidence.evidence` + `section_ref` TEXT NULL | the locator half of the D7 requirement |
| `evidence.evidence` — CHECK vocabulary on `source_type` | today it is unconstrained TEXT; `SEC_FILING` would insert unvalidated. Adding the CHECK requires first enumerating the values already in use |

Recommended hardening, independent of ingestion and arguably overdue:

- A DB-level CHECK `source_published_at IS NULL OR source_published_at <= captured_at` on `evidence.evidence`. The invariant is currently application-only; a DB constraint makes any future ingester's bypass impossible rather than merely unlikely.
- An index supporting instrument-scoped source selection through the link table.

`ON DELETE` policy: `RESTRICT` toward instruments and source documents.
Ingested corpus and Evidence must not be silently cascaded away.

---

# G. Testing strategy

| Layer | Tests |
| --- | --- |
| Temporal | genuine varied publication timestamps — the frozen `_AS_OF` fixture cannot exercise the gate. Boundary cases: equality, one second after, naive, `date` instead of `datetime`, `NULL` |
| Temporal, negative | a document whose stated publication instant is after capture must produce zero Evidence rows and a REJECTED artifact |
| Idempotency | ingest the same accession twice, concurrently and sequentially; assert exactly one `source_documents` row and an unchanged `captured_at` |
| Malformed | truncated / unparseable / missing-metadata documents → retained raw, no sections, terminal non-retryable job, distinguishable reason code |
| Failure classes | source-unavailable is retryable-with-backoff; malformed is not. Assert the two never collapse into one code |
| Identity | a ticker collision across issuers must not produce a `CONFIRMED` link; a `PROPOSED` link must not surface sources into a lens |
| Amendment | `10-K/A` creates a new row, lineage recorded, amended document unmutated, prior Evidence intact |
| Restatement | a restated period yields a new fact row; the original remains queryable; as-of queries at the original date do not see the restatement |
| Queue | reaper reclaims a stranded `RUNNING` job; backoff schedule is respected; `DEAD` at the attempt cap |
| Provenance | every READY artifact's Evidence resolves to a retained raw document and a `parser_version` |
| Egress | ingestion never receives holdings or notes; `assert_safe_research_egress` still applies |
| No network in tests | every source is a fixture. No test may perform outbound HTTP |

---

# H. Security and privacy considerations

- SEC filings are public disclosure documents and contain no Atlas user data.
  Ingestion is therefore **not** a user-data path, and no user identifier
  should ever appear in an ingestion job payload.
- Ingested corpus is **not user-owned**. It must not be exposed through the
  user-scoped Evidence endpoint. Any future corpus-browsing endpoint needs its
  own authorisation design, which is out of scope here.
- No credentials are required for public SEC access. If a commercial
  fundamental vendor is selected later, its credential handling is a separate
  security review, and credentials must come from configuration, never source.
- No secrets in logs. Log the source system, canonical id, and reason code —
  never full document bodies or response payloads.
- Outbound requests introduce SSRF-shaped risk if a source URL is ever taken
  from untrusted input. Document URLs must be derived from the source's own
  listing response, and the outbound client should be restricted to an
  allowlisted host set.
- Raw store access must be private, with no user-facing direct URLs.
- Document size limits are needed on the outbound path; the existing 1 MiB
  cap is inbound-only and does not apply.
- The egress denylist must continue to hold: no holdings, cost basis, or
  private notes may reach a source or provider.

---

# I. Operational considerations

- Ingestion is the first genuinely long-running, network-bound workload in
  Atlas. The queue's missing reaper (§E1) becomes a real availability issue,
  not a theoretical one.
- Single ingestion worker lane recommended for v0.1, both for respectful
  outbound rate and to sidestep the process-local rate limiter problem.
- Raw storage growth is unbounded in principle. A retention policy is needed
  before a broad universe is ingested; for a narrow v0.1 universe it is
  tractable.
- Backfill of historical filings is a bulk operation and must be explicitly
  rate-planned; it should not share a lane with incremental discovery.
- Observability needed: per-run counts of discovered / fetched / parsed /
  malformed / skipped-as-duplicate, and a visible `DEAD` job count.
- The fixture corpus should remain in place as a development and test path
  after ingestion exists; the frontend already discloses fixture-corpus
  provenance and that disclosure must switch honestly when real sources are
  used.

---

# J. What belongs in v0.1 versus later

**v0.1 (once authorised, and in this order):**

- Ports and fixture implementations for both boundaries.
- Issuer table, issuer↔instrument link table with `PROPOSED`/`CONFIRMED`.
- `source_documents` with the unique canonical-source key.
- Raw retention plus digest.
- Deterministic parsed layer with `parser_version`.
- `evidence.source_document_id` + `section_ref`.
- Job classes, idempotency keys, reaper, backoff.
- Amendment lineage recorded (not interpreted).
- Fundamental facts append-only with the source publication instant in the key.

**Later, explicitly deferred:**

- Any real SEC or vendor client.
- Corporate actions, ticker history, `effective_from` link temporality.
- Automated issuer↔instrument matching.
- XBRL concept normalisation across taxonomies and taxonomy versions.
- User-facing corpus browsing or filing search.
- "As originally reported" vs "as restated" presentation.
- Full-text search over filings.
- News — excluded by D7.
- Market data — Stage 13, unrelated.

---

# K. Unresolved decisions

## K1. Product decisions required

1. Which forms are in v0.1 scope (`10-K`/`10-Q` only, or `8-K` too)?
2. How far back do filings go?
3. Does a user see filing metadata (form, period, accession) in the UI, or is
   it provenance-only?
4. "As originally reported" or "as restated", or both?
5. Is ingestion ever user-triggerable, or scheduled/manual only?
6. What is shown for an instrument whose issuer link is only `PROPOSED`?
7. Which universe is ingested — the seeded instruments only, or broader?

## K2. Source / licensing decisions required

8. Is the structured fundamental source SEC XBRL (public) or a commercial
   vendor (licensed)? This determines whether the fundamental boundary can
   ship at all without a commercial decision.
9. If a vendor: redistribution and caching terms, and whether excerpts may be
   shown to users.
10. Confirmation of the acceptable outbound request rate and identifying
    header policy for public SEC access.
11. Raw-document retention duration and storage location.

## K3. Engineering decisions requiring authorisation

12. Migration `0003` authorisation and its exact contents.
13. Raw store technology (object storage versus local volume).
14. Whether `research` is the right schema for issuer/source-document tables
    or whether a new `sources` schema is cleaner.
15. Whether to add the DB-level temporal CHECK on `evidence.evidence` now
    (recommended) or with ingestion.
16. The enumerated `source_type` vocabulary, which must be established before
    a CHECK can be added.
17. Which issuer↔instrument link promotion methods are acceptable.

---

# L. Recommended implementation sequence

Each step is independently reviewable and independently revertible. No step
contacts an external source; a real source appears only after step 8, and
only with separate authorisation.

| Step | Content | Schema |
| --- | --- | --- |
| 0 | Close K1/K2 decisions needed to scope step 1 | none |
| 1 | Queue hardening: reaper, backoff, retryable-failure classification, tests | none |
| 2 | Evidence hardening: `source_type` vocabulary CHECK, DB temporal CHECK | migration |
| 3 | Issuer + link tables, `PROPOSED`/`CONFIRMED`, no automated matching | migration |
| 4 | `source_documents` + raw retention + digest, fixture source only | migration |
| 5 | Parsed layer with `parser_version`, deterministic, no LLM | migration |
| 6 | `evidence.source_document_id` + `section_ref`; pipeline source selection via `CONFIRMED` links; `input_digest` extended | migration |
| 7 | Fundamental facts append-only; restatement semantics and as-of query | migration |
| 8 | Amendment lineage recorded | migration |
| 9 | **Separately authorised:** real SEC client with outbound politeness, single lane | none |

Steps 2–8 can be one migration or several. That is a decision for whoever
authorises step 2; this assessment does not choose, and creates none.

---

# M. Assessment conclusion

The existing Stage 8 implementation is a good foundation for this work, and
the reason is specific: `SqlAlchemyEvidenceRepository.create` already calls
`validate_source_timestamps` as a choke point, so an SEC ingester cannot
introduce look-ahead bias through the normal write path, and the pipeline
already validates a whole Evidence set before writing any row, so partial
Evidence on temporal failure is already impossible.

The three real gaps are: **no source-document identity** (only a nullable
`source_url`, which does not satisfy D7's document-id-plus-locator
requirement), **no issuer identity** (and a globally unique `symbol` with no
venue, which makes ticker-based matching actively dangerous), and **a job
queue with no reaper, no backoff, and no retry usage** — adequate for
in-process research generation, not for long-running network ingestion.

The most consequential single modelling rule is that **structured
fundamental facts must be append-only with the source's publication instant
in the key.** Overwriting a restated figure in place would silently
reintroduce the exact look-ahead bias D-05 closed.

---

# N. 2026-09-11 re-verification

Read-only re-check against the live codebase. **No code, schema, seed, test,
credential, or external call was added by this pass.**

| Claim | Result |
| --- | --- |
| Research ports / `source_url`-only locator; no `source_document_id` | still accurate |
| Pipeline fixture corpus + full-set temporal gate + `retry=False` + no partial Evidence | still accurate |
| `temporal.py` reason order and NULL/naive/`date`/equality rules | still accurate |
| Evidence repository NFR-13 choke point; append-only port; artifact-owned visibility | still accurate |
| Unconstrained `source_type`; no DB temporal CHECK; no `integrity_hash` uniqueness | still accurate |
| No RUNNING reaper; no queue-computed backoff; only `research.generate` job class | still accurate |
| Frozen fixture `_AS_OF`; no SEC/CIK/accession/EDGAR code | still accurate |
| Alembic head = `0002`; no migration `0003`; no issuer/provider-id tables | still accurate |
| No outbound HTTP client or politeness limiter for filings | still accurate |
| Frontend provenance renders `source_url` | **corrected** — typed in client, not rendered in UI |
| Stage 13 / D18 | Stage 13 still unauthorised; D18 assessment exists but tables not landed; instrument ingest fail-closed strengthened (complementary, not a substitute for issuer identity) |

**Confirmation:** no SEC or EDGAR endpoint was contacted, no filing was
downloaded, no ingestion was implemented, no credential or provider was
added, no product decision was closed, PRD and ADR-001 were not modified,
and Stage 13 was not started.
