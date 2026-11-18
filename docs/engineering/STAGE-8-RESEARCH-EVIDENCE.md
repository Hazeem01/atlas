# Stage 8 — Research + Evidence Foundation

**Status:** Implemented (2026-08-28). Engineering note — does not close product decisions.  
**Related:** Tech Spec §9–§10 / §14.2 `/research` `/evidence` / §16–§17, Implementation Plan Stage 8, PRD FR-20–FR-25 / AC-19–AC-21 / POD-4 / POD-8.

## Scope

v0.1 Research Foundation:

- First-class **Evidence** (Stage 2 `evidence.evidence`)
- First-class **Research Artifacts** (Stage 2 `research.research_artifacts`)
- Artifact↔Evidence links (`research.research_artifact_evidence`)
- SHORT / MEDIUM / LONG research lenses (POD-4 vocabulary)
- Sourced summarisation only (no Predictions, Decisions, or recommendations)
- Provenance: generated-at, model version, prompt version, structured source list
- Async generation via existing PostgreSQL `jobs.jobs` (`research.generate`)
- Honest EMPTY / PENDING / REJECTED / FAILED states

**Out of scope:** Notes (Stage 9), Predictions, Decisions, Market Context UI, ML forecasts, alerts, paper trading, brokers, portfolio optimisation, historical analogues.

## Architecture

```
HTTP → AuthenticatedPrincipal → ResearchService
        → InstrumentService (EQUITY/ETF eligibility)
        → ResearchRepository / EvidenceRepository → PostgreSQL (Stage 2 tables)
        → JobQueue (Postgres FOR UPDATE SKIP LOCKED)
        → ResearchProvider port (fixture-dev adapter)

Worker → claim research.generate
       → load instrument + fixture corpus sources
       → ResearchProvider.generate(context)
       → deterministic validation
       → persist Evidence + artifact links + READY|REJECTED|FAILED
```

Business logic does **not** live in FastAPI handlers, frontend components, or prompts alone.

## Evidence semantics

Evidence is a sourced, time-stamped claim or excerpt Atlas is willing to treat as an input to later reasoning.

Evidence is **not** a Prediction, Recommendation, Decision, or portfolio instruction.

Rules:

1. Only the research pipeline mints Evidence used for sourced research.
2. Evidence must reference an actual supplied source (no invented provenance).
3. READY artifacts require ≥1 Evidence link.
4. Unsupported claims are omitted or surfaced as unavailable — never fabricated.

**Retention (D10 open):** Evidence remains persisted; no scheduled deletion. Retention is provisional pending D10.

## Research Artifact model

Uses Stage 2 columns: `instrument_id`, `horizon`, `status` (`PENDING`/`READY`/`REJECTED`/`FAILED`), `body`, `model_version`, `prompt_version`, `input_digest`, `validation_errors`, `generated_at`, optional `user_id`.

Stage 8 generation is **user-scoped** (`user_id` set). Shared instrument-level artifacts (`user_id` NULL) remain schema-compatible but are not emitted by the generate path.

## Horizon model

| Code | Definition |
| --- | --- |
| SHORT | 1–20 trading days |
| MEDIUM | 1–6 months |
| LONG | 1+ years |

These are research organisation lenses, not prediction horizons.

## Provider / source abstraction

`ResearchProvider` port (`modules/research/ports.py`):

- `generate(context) -> ResearchProviderResult`
- `health() -> ResearchProviderHealth`

`LLM_PROVIDER=fake` (default) selects `FixtureResearchProvider` — a deterministic development/test adapter.

**This is not a production LLM and not the production AI corpus (D7 open).**

Corpus fallback: `infrastructure/research/fixture_corpus.py` — controlled snippets for AAPL/MSFT/SPY/VTI. Not SEC filings, licensed news, or web scraping.

Provider inputs contain instrument/source material and optional fixture quote context only. **Never** portfolio quantities, average cost, acquired dates, or private notes (D17 open).

## Validation rules

`modules/research/domain/validation.py` applies deterministic gates before READY:

- Missing / empty supplied sources
- Empty Evidence set
- Evidence claim not supported by a supplied source excerpt
- Prohibited recommendation/prediction language (directives, target price, will rise/fall, guaranteed, etc.)
- Invented decimal numeric claims not present in the supplied context bundle
- Missing model/prompt version metadata

On failure: artifact → `REJECTED` with `validation_errors`; no READY presentation; no fake Evidence published as sourced research.

## Research lifecycle

```
REQUESTED (POST generate)
  → PENDING artifact + jobs.jobs row (research.generate)
  → worker claims (FOR UPDATE SKIP LOCKED)
  → RUNNING
  → SUCCEEDED job + READY|REJECTED|FAILED artifact
```

Idempotency:

- Job `idempotency_key = research.generate:{artifact_id}`
- Re-processing a READY/REJECTED/FAILED artifact completes the job without duplicating Evidence links

## API (Tech Spec §14.2)

| Method | Route | Auth | Purpose |
| --- | --- | --- | --- |
| GET | `/api/v1/research/{id_or_symbol}` | Yes | All lenses (or `?horizon=` for one) |
| POST | `/api/v1/research/{id_or_symbol}/generate` | Yes | Enqueue generation `{ "horizon" }` → 202 |
| GET | `/api/v1/research/artifacts/{artifact_id}/evidence` | Yes | Provenance list |
| GET | `/api/v1/evidence/{evidence_id}` | Yes | Evidence detail |

### Errors

| Code | HTTP | Meaning |
| --- | --- | --- |
| `UNAUTHENTICATED` | 401 | No valid session |
| `NOT_IN_UNIVERSE` | 404 | Unknown instrument |
| `UNSUPPORTED_INSTRUMENT` | 404 | Non EQUITY/ETF |
| `INVALID_HORIZON` | 422 | Horizon outside POD-4 |
| `GENERATION_IN_PROGRESS` | 409 | PENDING already exists for lens |
| `LLM_UNAVAILABLE` | 503 | Provider fail-closed / unsupported provider |
| `ARTIFACT_NOT_FOUND` / `EVIDENCE_NOT_FOUND` | 404 | Missing or not owned |

Cross-user access returns 404 (no existence leak).

## Frontend

Instrument page (`/instruments/[symbol]`) exposes three distinct lenses:

- Short-term / Medium-term / Long-term
- EMPTY → request research
- PENDING → generating state
- READY → body + generated-at + model/prompt + provenance panel
- REJECTED / FAILED → unavailable + retry

No recommendation cards, prediction cards, target-price UI, buy/sell buttons, Decision UI, or Market Context dashboard.

## Worker

```bash
make worker
# or: python -m atlas.worker [--once] [--poll 1.0]
```

Processes `research.generate` only in Stage 8.

## Testing

- Unit: horizon, prohibited language, missing sources, invented numbers, valid acceptance, fixture provider
- Integration: job create/claim/complete, Evidence links, provenance, provider failure, validation reject, retry idempotency, auth, ownership isolation
- Frontend: three horizons, empty/generating/failure/ready labels, framing copy checks

## Unresolved product decisions

Engineering fallbacks are **not** decisions. Still open:

- D3 — market-data vendor/cadence
- D4 — universe cutoff
- D5 — cash
- D6 — cost basis
- D7 — AI corpus
- D8 — alerts
- D9 — authentication provider
- D10 — Evidence retention
- D14 — legal framing
- D17 — third-party LLM handling
- D18 — canonical instrument identifiers

## Deviations from technical specification

1. **GET without `horizon`:** returns all three lenses for the instrument UI (Tech Spec documents per-lens GET; both shapes supported).
2. **ResearchProvider vs LlmProvider:** Stage 8 exposes a research-domain `ResearchProvider` port (fixture adapter). A production LLM adapter remains gated on D7/D17; `LLM_PROVIDER` selects the research adapter today.
3. **Numeric invention check:** validates decimal (price-like) tokens to avoid false positives on ISO timestamps and POD-4 integer ranges in prose.
4. **No new migration:** Stage 2 schema reused as-is.

## Migrations

None. Stage 8 reuses `0002_stage2_research_foundation`.
