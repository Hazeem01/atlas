# Stage 13 — Pre-Flight Assessment

**Date:** 2026-08-28
**Type:** Read-only engineering assessment. **Stage 13 is NOT authorised and has
NOT been started.** No production code, schema, migration, fixture, PRD, ADR or
product decision was modified by this pass. No vendor adapter was written, no
credentials were added, and no real provider API call was made.

**Authoritative decisions assumed as input (as supplied):**

- **D3** — 15-minute delayed market data. **Massive is preferred/provisional,
  pending commercial confirmation.** This document does not change that status.
- **D4** — universe is all major-exchange US common stocks and ETFs.
- **D7** — structured market/fundamental data + SEC filings; news excluded.
- **D9** — email/password + Atlas-managed sessions.
- **D14** — informational research tool, not investment advice.
- **D17** — minimise third-party LLM data.
- **D18** — UUID is canonical instrument identity; provider identifiers are
  separate.

**Authoritative inputs read:** `docs/product/PRD-v0.1.md`,
`docs/decisions/ADR-001-initial-architecture.md`,
`docs/architecture/TECHNICAL-SPECIFICATION-v0.1.md`,
`docs/engineering/IMPLEMENTATION-PLAN-v0.1.md`,
`docs/decisions/PRODUCT-OWNER-DECISIONS.md`,
`docs/engineering/D18-SCHEMA-IMPACT.md`,
`docs/engineering/MARKET-DATA-VENDOR-EVALUATION.md`,
`docs/engineering/STAGE-4-MARKET-DATA.md`,
`docs/engineering/STAGE-12-ACCEPTANCE-TESTING.md`,
`docs/engineering/STAGE-12.1-ACCEPTANCE-CLEANUP.md`, `AGENTS.md`, and the
backend/web source tree.

**Document consistency note.** `IMPLEMENTATION-PLAN-v0.1.md` §"Gating status"
(line 742) still records **D9 as open** and D3 as freshness-closed with the
vendor provisional. The decision set supplied for this pre-flight records D9 as
closed (email/password + Atlas-managed sessions). This document proceeds on the
supplied decision set, but the plan and POD register are **not** edited here —
reconciling them is a required pre-Stage-13 action (see §B1).

---

## 0. Scope separation used throughout

Every finding below is placed in exactly one of five buckets:

| Bucket | Meaning |
|---|---|
| **A — Already implemented** | Exists today, verified in source. No Stage 13 work. |
| **B — Required before Stage 13** | Must be resolved/decided before Stage 13 is authorised. |
| **C — Stage 13 implementation work** | In-scope engineering once authorised. |
| **D — Vendor-dependent** | Blocked on commercial confirmation or vendor documentation. |
| **E — Post-integration validation** | Provable only after a real provider is wired. |

---

# A. Already implemented

## A1. MarketDataProvider / MarketDataStore ports and contracts

`backend/atlas/modules/market_data/ports.py` defines two `typing.Protocol`
ports — structural typing, so an adapter needs no inheritance or registration.

```24:50:backend/atlas/modules/market_data/ports.py
class MarketDataProvider(Protocol):
    """Replaceable market-data source (Tech Spec §15.1)."""

    def search_symbols(self, query: str) -> list[ProviderInstrumentRef]: ...
    def get_quote(self, vendor_symbol: str) -> ProviderQuote | None: ...
    def get_price_history(
        self, vendor_symbol: str, start: date, end: date,
    ) -> list[ProviderBar] | None: ...
    def health(self) -> ProviderHealth: ...
```

`MarketDataStore` (lines 53–78) exposes `append_quote`, `latest_quote`,
`upsert_history`, `get_history`.

Domain types in `modules/market_data/domain/models.py` are five frozen slotted
dataclasses. The adapter boundary is `ProviderInstrumentRef`, `ProviderQuote`,
`ProviderBar`, `ProviderHealth`; the application boundary is `Quote` /
`PriceHistory` / `HistoryPoint`, which carry `instrument_id: UUID`. The seam is
already D18-shaped: providers know only a `vendor_symbol`, the service owns
canonical identity.

Closed vocabularies (lines 21–26):

```21:26:backend/atlas/modules/market_data/domain/models.py
QuoteCadence = Literal["DELAYED", "EOD"]
QuoteAvailability = Literal["AVAILABLE", "MISSING", "STALE"]
AdjustmentPolicy = Literal["SPLIT_ADJUSTED", "UNADJUSTED"]

FIXTURE_PROVIDER_SOURCE: Final = "fixture-dev"
DEFAULT_ADJUSTMENT_POLICY: Final[AdjustmentPolicy] = "SPLIT_ADJUSTED"
```

There is deliberately **no `LIVE` or `REALTIME` cadence**, which is exactly
right for D3 at 15-minute delayed.

Errors (`domain/errors.py`): `QuoteUnavailableError`,
`HistoryUnavailableError`, `ProviderUnavailableError`. The last carries a
`safe_message` and its docstring forbids exposing vendor credentials or raw
vendor error strings.

Freshness (`domain/freshness.py`): `_STALE_AFTER = timedelta(days=7)`,
`classify_availability`, `is_delayed_cadence`, `availability_for_as_of`.

## A2. MarketDataService behaviour

`backend/atlas/application/market_data_service.py`. Constructor takes
`InstrumentService`, `MarketDataProvider`, `MarketDataStore`, and keyword-only
`persist: bool = True`.

Already correct for a real provider:

- **Vendor errors cannot leak.** Any non-`ProviderUnavailableError` exception is
  re-raised as `ProviderUnavailableError` (lines 58–60) with `from exc`, so the
  cause is preserved in logs but not in the response.
- **Missing data is never fabricated.** `None` → `QuoteUnavailableError`;
  `None` or empty bars → `HistoryUnavailableError` (lines 104–105).
- **Bitemporal split exists.** `as_of` is the provider's timestamp;
  `observed_at = utc_now()` is stamped by Atlas at fetch time (line 71).
- **Labels are computed by Atlas, not trusted from the vendor.**
  `is_delayed` and `availability` are derived in the service (lines 73–75).
- `try_quote_for_instrument` (134–139) swallows only missing-data and
  deliberately propagates provider outages.

## A3. FixtureMarketDataProvider — the contract a real adapter must satisfy

`backend/atlas/infrastructure/market_data/fake_provider.py` +
`fixture_universe.py`. From reading both, plus the service and the DI gate, the
**exact** contract a production adapter must satisfy is:

1. Structurally implement the four `MarketDataProvider` methods.
2. Return **only** normalised `Provider*` types. No vendor SDK object, dict or
   raw JSON may cross the adapter boundary.
3. Return `None` for missing data (`get_quote`) and `None`/`[]` for missing
   history. **Never synthesise, interpolate or carry forward a price.**
4. `as_of` and `provider_native_as_of` must be **timezone-aware UTC**;
   `freshness.availability_for_as_of` subtracts from `datetime.now(UTC)` and
   raises `TypeError` on naive datetimes.
5. `cadence` must be `"DELAYED"` or `"EOD"`. Under D3, 15-minute delayed data is
   `"DELAYED"`. A vendor claiming real-time must still be labelled `"DELAYED"`
   unless a decision explicitly re-opens this.
6. Every bar must carry an `adjustment_policy`, and it must be **consistent
   across a single `get_price_history` call** — the service reads
   `adjustment_policy`, `source` and `currency` from `bars[0]` only
   (lines 107–108) and applies them to the whole series.
7. `health()` must never raise and must never include credentials; it feeds
   `provider_source_label()`.
8. Prices as `Decimal`, matching `Numeric(20, 8)`. Currency is effectively
   pinned to `USD` by a DB check constraint.
9. Raise `ProviderUnavailableError` with a client-safe message for outages,
   rate-limit exhaustion and timeouts.
10. Accept the **canonical Atlas symbol** as its input argument today
    (`market_data_service.py:55,98` pass `instrument.symbol`) and perform any
    vendor symbol mapping **inside** the adapter.

Determinism note for tests: fixture history is fully deterministic (weekday-only
series, `+0.25 * day_index` drift, ascending `session_date`); fixture **quotes
are not**, because `as_of` derives from wall-clock `utc_now()` (lines 96–107).
Price per symbol is stable; only the timestamp moves.

## A4. Provider selection is already fail-closed

`backend/atlas/api/deps.py` refuses to invent a vendor:

```100:108:backend/atlas/api/deps.py
    name = settings.market_data_provider.strip().lower()
    if name in {"fake", "fixture", "fixture-dev"}:
        return _fixture_provider
    # Do not silently invent a production vendor while D3 is open.
    msg = (
        f"Unsupported MARKET_DATA_PROVIDER={settings.market_data_provider!r}. "
        "Stage 4 supports only fake/fixture while D3 remains open."
    )
    raise ApiError(503, "PROVIDER_UNAVAILABLE", msg)
```

This is the single wiring point a Stage 13 adapter must be added to. Note the
return type annotations there are the **concrete** `FixtureMarketDataProvider`,
not the `MarketDataProvider` protocol — they need widening (§C1).

## A5. InstrumentService and instrument resolution

`backend/atlas/application/instrument_service.py`:

- `get_by_symbol` (33–43) normalises `strip().upper()`, rejects empty strings,
  NUL bytes, control characters below ordinal 32, and symbols longer than 32
  characters — all as `InstrumentNotFoundError`.
- `get_by_id_or_symbol` (45–54) tries `UUID(key)` first, falls back to symbol on
  `ValueError` or `InstrumentNotFoundError`. This is the resolver used by nearly
  every route, and it is already UUID-first.
- `_require_supported` (64–67) enforces `V0_1_ENABLED_INSTRUMENT_TYPES =
  {EQUITY, ETF}` — aligned with D4.

`instrument_type` is a plain string constant set, not a Python or Postgres enum
(`modules/instruments/domain/instrument_type.py:11-45`), so future types need no
identity rewrite.

## A6. Market-data persistence models and constraints

`backend/atlas/infrastructure/persistence/models/market_data.py`, schema
`market_data`, both tables `ondelete="RESTRICT"` FK to
`instruments.instruments.id`.

**`market_quotes`** — append-only. Columns: `id`, `instrument_id`, `price
Numeric(20,8)`, `currency CHAR(3)`, `as_of tz-aware`, `observed_at tz-aware`,
`source Text`, `is_delayed Boolean`, `created_at`. Constraints:
`CheckConstraint("currency = 'USD'")` and descending composite index
`ix_market_quotes_instrument_id_as_of` on `(instrument_id, as_of DESC)`.
**No unique constraint** — repeated fetches append duplicate rows by design.

**`market_price_history`** — upsert by natural key:

```66:77:backend/atlas/infrastructure/persistence/models/market_data.py
        UniqueConstraint(
            "instrument_id",
            "session_date",
            "adjustment_policy",
            "source",
            name="uq_market_price_history_instrument_session_policy_source",
        ),
        Index(
            "ix_market_price_history_instrument_id_session_date",
            "instrument_id",
            "session_date",
        ),
```

The four-part key is what makes history ingestion **idempotent**, and including
`adjustment_policy` and `source` means the same session can coexist across
providers and policies without silent overwrite. `open/high/low/volume` are
nullable; `close` is not.

## A7. Portfolio calculation dependencies

`backend/atlas/calculation/portfolio.py` has **zero** market-data dependency, by
design (docstring lines 1–5: no FastAPI, SQLAlchemy, HTTP, LLM, vendor SDK or
system clock). Prices enter only via `HoldingPriceInput.price: Decimal | None`.
`compute_snapshot` keeps unpriced holdings visible with `market_value=None`,
`weight=None`, `priced=False`, and excludes them from the weight denominator
(lines 81–95). No divide-by-zero. This satisfies the AGENTS.md requirement that
deterministic calculations stay outside vendor and LLM code paths, and it means
a real provider cannot change portfolio arithmetic.

`application/portfolio_service.py` is the only portfolio↔market-data coupling:
`_safe_quote` (206–214) returns `(None, True)` on provider outage;
`_pricing_status` (216–226) yields `PRICED` / `MISSING_PRICE` with reason
`PROVIDER_UNAVAILABLE` or `MISSING_PRICE`; portfolio `as_of` is
`max(quote.as_of)` across priced holdings (line 185).

## A8. Research / evidence dependencies on market data

- `application/research_pipeline.py` depends on `MarketDataService` **only for
  optional quote enrichment**: `QuoteUnavailableError` and
  `ProviderUnavailableError` are caught (126–136) and research continues with
  `price = None`. Research never fails on missing market data.
- `application/research_service.py` has **no** market-data dependency at all.
- **Look-ahead enforcement already exists** (NFR-13, closed in Stage 12.1):
  `research_pipeline.py:171-193` validates `validate_source_timestamps` over the
  whole evidence set before any row is written, and
  `infrastructure/evidence/sqlalchemy_repository.py:66-69` re-checks at the
  persistence boundary. `modules/evidence/domain/temporal.py` enforces
  `source_published_at <= captured_at` in UTC, rejects naive datetimes, and
  never substitutes `captured_at` for a missing publish time.

This is the control that makes real provider timestamps safe to ingest —
provided the adapter supplies genuine tz-aware publish/observation times (§C6).

## A9. Frontend cadence assumptions

- `apps/web/lib/instruments/display.ts:30-47` — `cadenceLabel` **maps
  `LIVE`/`REAL_TIME`/`REALTIME` down to "Delayed"**. A UI-side guard already
  exists against a vendor claiming live data.
- `freshnessSummary` (78–96) renders `availability · cadence · as of X` and
  appends `(stale — not current delayed/EOD data)`.
- `apps/web/lib/api/instruments.ts` — all fetchers use `cache: "no-store"`.
- `apps/web/app/instruments/[symbol]/page.tsx` — `HISTORY_LOOKBACK_DAYS = 90`
  fixed window; `RESEARCH_POLL_MS = 2000` is the **only** poll in the app and
  polls research lenses only. **Quotes and history are never re-fetched after
  mount.** There is therefore no client-side cadence assumption to break, but
  also no refresh story for 15-minute delayed data (§C8).
- `apps/web/lib/instruments/chart.ts` drops `NaN` closes and never interpolates.
- `apps/web/lib/framing.ts` asserts data "is never live or real-time" and
  `MARKET_DATA_FIXTURE_NOTE` declares fixture-only. **Both strings are asserted
  by `apps/web/lib/framing.test.ts`.**

## A10. D18 — what already satisfies it

Independently verified, and consistent with the existing
`docs/engineering/D18-SCHEMA-IMPACT.md` (assessment-only, 2026-08-28):

- Instrument PK is a surrogate UUID (`persistence/mixins.py:17-25`).
- **All seven referencing tables key on `instrument_id UUID`** — `portfolio.holdings`,
  `watchlist.watchlist_items`, `market_data.market_quotes`,
  `market_data.market_price_history`, `research.research_artifacts`,
  `evidence.evidence`, `notes.notes`.
- **No table denormalises symbol.** Grep of the persistence models package
  returns `symbol` only in `instruments.py`.
- **Zero foreign keys change under D18, and no existing row data needs
  rewriting.** D18 is therefore additive.

## A11. Ops surface that exists

`Makefile` (install, db-up/down, migrate, seed-instruments, api, worker, lint,
typecheck, test, web-*, `skeleton-check`), `.github/workflows/ci.yml` (backend
job with Postgres 16 + ruff + mypy + `alembic upgrade head` + pytest; web job
with ESLint + `tsc --noEmit`), `docker-compose.yml` (Postgres 16-alpine, host
port 5433), `.env.example` (57 lines), and pydantic-settings config with
per-field `validation_alias`, `resolved_session_secret` gating, and
`cookie_secure` outside local/test.

---

# B. Required before Stage 13 is authorised

**B1. Reconcile the decision register.** `IMPLEMENTATION-PLAN-v0.1.md:742` and
`docs/decisions/PRODUCT-OWNER-DECISIONS.md` record D9 as open and the vendor as
unselected. The supplied decision set closes D9. These must agree before Stage
13, because the plan's Stage 13 dependency line gates production integrations on
D3/D9/D17. Not edited by this pass.

**B2. Confirm D3 vendor commercially.** D3's freshness is closed at 15-minute
delayed; **Massive remains preferred/provisional pending commercial
display-entitlement confirmation** and no subscription has been purchased. This
document does not change that. Stage 13 may proceed on fixtures with non-prod
labelling (per the plan's Stage 13 dependencies), but **cannot** wire a real
provider until B2 closes.

**B3. Decide whether D18 migration 0003 precedes or follows Stage 13.** A real
adapter needs a vendor-symbol mapping; today the service assumes *Atlas symbol
== vendor symbol*. Either (a) land the D18 provider-identifier table first, or
(b) explicitly accept adapter-internal mapping for one vendor as an interim.
This is a **product/architecture decision requiring human approval** and is not
made here. **No Alembic 0003 was created.**

**B4. Decide ticker-rename policy.** See §B6 — this is a data-integrity decision,
not just an engineering task.

**B5. Deployment target has no configuration at all.** There is **no
Dockerfile, no `railway.json`/`railway.toml`, no Procfile, and no
`infrastructure/railway/`** — `infrastructure/` contains only `README.md`. Stage
13's deployment half starts from zero.

**B6. Ticker rename risk (newly confirmed blocker, D18).** The hazard is not the
schema, it is the **write path**:

- `SqlAlchemyInstrumentRepository.upsert` resolves the existing row **by symbol**
  (`infrastructure/instruments/sqlalchemy_repository.py:68`), not by
  `record.id`. A renamed ticker arriving through seeding or any future ingestion
  therefore creates a **second instrument row with a new UUID**.
- Existing holdings, watchlist entries, notes, quotes, price history, research
  artifacts and evidence remain bound to the **old** UUID. A user's position
  silently splits across two instruments and the new row starts with no history.
- `seed_fixture_instruments` (`infrastructure/instruments/seed.py:27`) inherits
  this behaviour; re-seed idempotency depends entirely on symbol stability.
- Research `input_digest` is symbol-derived
  (`application/research_pipeline.py:111,139`;
  `infrastructure/research/fixture_corpus.py:204,224`), so a rename invalidates
  cached artifact lookups.
- `jobs.jobs` has **no instrument foreign key** — instrument references travel
  inside `payload` JSONB, outside referential integrity. Confirm they carry
  UUIDs, not symbols.

A real provider makes renames a live operational event rather than a theoretical
one, so B4/B6 must be settled before real ingestion is enabled.

---

# C. Stage 13 implementation work (once authorised)

## C1. Adapter and wiring

1. New adapter module under `backend/atlas/infrastructure/market_data/`
   implementing the §A3 contract. Vendor HTTP client confined to that module.
2. Extend `api/deps.get_market_data_provider` with the new provider name, and
   **widen the return annotations** from `FixtureMarketDataProvider` to the
   `MarketDataProvider` protocol.
3. Keep the fail-closed `else` branch: an unknown `MARKET_DATA_PROVIDER` must
   continue to raise `503 PROVIDER_UNAVAILABLE`.
4. Note `worker.py:39-41` constructs its **own** `FixtureMarketDataProvider()`
   rather than the `deps.py` singleton — worker provider selection must be
   routed through the same factory or it will silently stay on fixtures.

## C2. Ingestion flow and idempotency

- **History** is already idempotent via
  `uq_market_price_history_instrument_session_policy_source` and a Postgres
  `on_conflict_do_update`. Two Stage 13 improvements are needed:
  `sqlalchemy_store.upsert_history` issues **one statement per bar** (a
  row-at-a-time loop), which is acceptable for 90 fixture days and not for
  backfill; and it ends with a bare `assert` (line 124) that vanishes under
  `python -O`.
- **Quotes are not idempotent** — `market_quotes` has no unique constraint and
  `MarketDataService` performs **no caching and no read-through**. Every quote
  request calls the vendor and appends a row. With a real vendor this is both a
  rate-limit and a table-growth problem (§C4, §C9).
- Job-level idempotency already exists (`research.generate:{id}` pattern) and
  should be reused for any scheduled ingest key, e.g.
  `market_data.ingest:{instrument_id}:{session_date}`.

## C3. Missing / stale / delayed / malformed / unavailable handling

Existing behaviour to preserve, and the gaps to close:

| Case | Today | Stage 13 work |
|---|---|---|
| Missing quote | `QuoteUnavailableError` → `404 NO_DATA` | none |
| Missing history | `None`/`[]` → `404 NO_DATA` | none |
| Stale | `_STALE_AFTER = 7 days`, recomputed on read | Threshold is an engineering constant, not configurable, and is far looser than 15-minute delayed. Stage 13 should introduce a **cadence-aware** threshold. |
| Delayed | `is_delayed_cadence("DELAYED")` | none |
| Malformed | Caught by the blanket `except Exception` → `ProviderUnavailableError` | Wrong classification: a malformed payload is a **data** fault, not an outage. Add explicit adapter-side validation that maps to missing-data or a distinct error. |
| Provider unavailable | `503 PROVIDER_UNAVAILABLE`, no vendor text | Add timeout, bounded retry with backoff, and circuit-breaking inside the adapter. |

Two related defects worth recording:

- **`availability` is recomputed against the current clock on every read**
  (`sqlalchemy_store._row_to_quote`), so a persisted row can change
  classification over time. Correct for display, surprising for audit.
- **`cadence` is lossy on round-trip.** `market_quotes` stores only
  `is_delayed: bool`; `cadence` is re-derived and `provider_native_as_of` and
  `ProviderQuote.metadata` are **discarded**. With one fixture cadence pair this
  is harmless; with a real vendor it loses provenance required by AGENTS.md
  ("every prediction traceable to inputs and timestamp"). Fixing it needs a
  schema change and is therefore explicitly **out of scope here** (§B3).
- **A `STALE` quote with a price is still reported `PRICED`** by
  `portfolio_service._pricing_status` — availability is not consulted. Under a
  real feed this should be revisited.

## C4. Rate limiting, timeouts, budget

No HTTP timeout, retry or rate-limit budget exists anywhere in the market-data
path today (there was never an outbound call). `portfolio_service._build_view`
fetches **one quote per holding in a loop** (lines 131–137) — N+1 provider calls
per portfolio read, no batching, no caching. `watchlist_service.py:67` and
`api/instruments.py:165` have the same shape. This is the single largest
real-vendor risk in the codebase and requires a batch-quote path or a cache
before any real provider is enabled.

## C5. Configuration (no credentials added)

Already declared and **currently unread anywhere in the codebase**:

```100:108:backend/atlas/config/settings.py
    market_data_api_key: str | None = Field(
        default=None,
        validation_alias="MARKET_DATA_API_KEY",
    )
    llm_api_key: str | None = Field(default=None, validation_alias="LLM_API_KEY")
    market_data_provider: str = Field(
        default="fake",
        validation_alias="MARKET_DATA_PROVIDER",
    )
```

Stage 13 requirements, following existing patterns:

- Narrow `market_data_provider` to a `Literal[...]` (pattern: `app_env`).
- Add a `resolved_market_data_api_key` **property** that raises outside
  local/test when a real provider is selected — mirroring
  `resolved_session_secret` (140–148).
- Add base-URL / timeout / retry-budget settings with `validation_alias` and
  `ge`/`le` bounds.
- Document keys in `.env.example` with **empty values only**, as today.
- `tests/integration/test_stage4_instruments_market_data.py:290` already asserts
  `market_data_api_key` never appears in a response body — extend that pattern
  to logs and to `health()`.

**No credentials, keys, tokens or vendor endpoints were added by this pass.**

## C6. SEC ingestion boundary (D7)

**Nothing exists.** There is no SEC/EDGAR/filings/fundamentals model, table,
port or adapter. The only matches are fixture strings —
`fixture_corpus.py` docstring line 5 and `source_url="fixture://fundamentals/…"`
entries with `source_type="VENDOR_FUNDAMENTAL"`, plus the literal `"SEC 10-K"`
in `tests/integration/factories.py:116`.

Boundary implications:

- `evidence.evidence.source_type` is unconstrained `TEXT`, so a `SEC_FILING`
  value needs **no schema change** — but equally nothing validates today's
  values. A vocabulary check constraint is worth adding when SEC lands.
- D7 excludes news. The evidence source vocabulary should be constrained to
  structured/fundamental/filing types so a news feed cannot enter by accident.
- SEC filings have a genuine `source_published_at` (filing/acceptance date),
  which is exactly what `temporal.py` needs and what the frozen fixture
  `_AS_OF = 2026-08-01T16:00Z` cannot exercise. SEC ingestion is the first real
  test of NFR-13.
- **Recommendation:** SEC ingestion is a **separate stage from the market-data
  vendor adapter**, with its own port. Bundling them into Stage 13 would couple
  two unrelated vendor risks. This needs human approval.

## C7. Retention and caching

`.env.example` lines 55–56 carry commented-out `UNIVERSE_LIST_PATH` and
`RETENTION_DAYS` placeholders — neither is implemented. Implications:

- `market_quotes` is append-only with no unique key and no pruning. Under a real
  15-minute feed with per-request appends (§C2), growth is unbounded.
- Any cache must respect D3: a cached quote's `as_of` must be the **vendor's**
  timestamp, never the cache-write time, or the delay label becomes false.
- Vendor redistribution/retention limits are **vendor-dependent** (§D3).
- `RESTRICT` FKs from both market-data tables to instruments mean retention
  pruning must delete market-data rows before any instrument row.

## C8. Frontend work

- `apps/web/lib/framing.ts` fixture-note copy and the corresponding
  `framing.test.ts` assertions must be updated **together** when the source
  label stops being `fixture-dev`. Keep the "never live or real-time" assertion.
- Keep the `cadenceLabel` `LIVE → Delayed` downgrade guard.
- Decide a quote-refresh story for 15-minute delayed data: there is currently no
  quote polling and no manual refresh control.
- `as_of` is rendered as ISO UTC; consider explicit "delayed by ~15 minutes"
  copy under D3 and D14.
- History endpoint has **no maximum range** and does not reject future dates
  (`api/market_data.py:164-165` checks only `to_date >= from_date`) — a real
  vendor makes an unbounded range a cost and rate-limit exposure.

## C9. Deployment / Railway (per plan Stage 13)

Provision web + api + worker + Postgres; run migrations as a release step;
secrets in the platform only; add Makefile deploy/smoke targets;
add `web-build` to `skeleton-check` (currently omitted); add `npm run test:unit`
and `next build` to the web CI job (currently absent). Note the local Postgres
port is **5433** while CI uses **5432** — deployment config must not assume
either.

---

# D. Vendor-dependent work (blocked on commercial confirmation)

**D1.** Vendor selection itself. D3 keeps Massive **preferred/provisional pending
commercial confirmation**; Alpaca withdrawn; no subscription purchased.
**Unchanged by this document.**

**D2.** Display/redistribution entitlement for 15-minute delayed data — governs
what the UI may show and to whom.

**D3.** Retention and caching limits permitted by the vendor licence (§C7).

**D4.** Vendor symbol vocabulary and rename/corporate-action feed — determines
whether the D18 mapping table can be populated authoritatively (§B3, §B6).

**D5.** Universe coverage proof against D4 (all major-exchange US common stocks
and ETFs) and how the vendor delimits "major exchange".

**D6.** Adjustment-policy semantics: whether the vendor returns split-adjusted,
total-return-adjusted or unadjusted bars, and whether it is consistent within a
single response (the service assumes it is — §A3 item 6).

**D7.** Rate limits, quotas, batch-quote endpoint availability and pricing tier —
directly determines whether §C4 needs batching, caching, or both.

**D8.** Timestamp semantics: whether the vendor exposes a true exchange
timestamp distinct from its own publish time (feeds `provider_native_as_of`).

**D9.** SLA/uptime posture, for the NFR-7 best-effort statement in Stage 13's
acceptance criteria.

---

# E. Post-integration validation

## E1. Tests that must remain fixture-backed

These assert on deterministic values a real vendor cannot guarantee and must
**not** be repointed at a live provider:

- `backend/tests/unit/test_stage4_instruments_market_data.py`
- `backend/tests/unit/test_stage5_watchlist.py`
- `backend/tests/unit/test_stage6_portfolio.py`
- `backend/tests/unit/test_stage8_research_provider.py`
- `backend/tests/integration/test_stage4_instruments_market_data.py`
- `backend/tests/integration/test_stage5_watchlist.py`
- `backend/tests/integration/test_stage6_portfolio.py`
- `backend/tests/integration/test_stage8_research.py`
- `backend/tests/integration/test_stage9_notes.py`
- `backend/tests/integration/test_stage12_1_evidence_temporal.py`
- `backend/tests/integration/test_zz_stage10_journeys.py`,
  `test_zz_stage12_acceptance.py`, `test_zz_stage12_performance.py`

Specific fixture couplings that would break under a real vendor: the
`ZZNQ`/`ZZNH`/`ZZST` negative-path symbols, the `_BASE_PRICES` values, the
`fixture-dev` source label, the 14-day stale offset, the weekday-only
`+0.25`/day series, the frozen corpus `_AS_OF`, and `fail_closed` toggling via
`get_fixture_provider_for_tests()` (which has no vendor equivalent).

Genuinely vendor-independent and safe either way:
`test_stage6_portfolio_calculation.py`, `test_evidence_temporal.py`,
`test_instrument_type.py`, `test_holding_quantity.py`, `test_horizons.py`.

CI must continue to run with `MARKET_DATA_PROVIDER=fake` and **no vendor
credentials present** — this is a hard requirement, not a preference.

## E2. Tests required for a real provider adapter

All against **recorded/stubbed** vendor payloads, never live calls in CI:

1. **Contract conformance** — adapter satisfies `MarketDataProvider`
   structurally; mypy proves it at the DI seam.
2. **Normalisation** — recorded vendor payload → exact expected
   `ProviderQuote` / `ProviderBar`, including `Decimal` precision and tz-aware
   UTC `as_of`.
3. **Cadence labelling** — never emits anything but `DELAYED`/`EOD`; a vendor
   field claiming real-time still yields `DELAYED`.
4. **Missing data** — vendor 404 / empty / null-price → `None`, not a fabricated
   price; asserts the resulting `404 NO_DATA`.
5. **Malformed payloads** — truncated JSON, string price, missing timestamp,
   naive timestamp, wrong currency, negative price, `to < from` — each maps to a
   defined outcome and **never** to a persisted row.
6. **Outage** — timeout, 429, 500, DNS failure, TLS failure → all become
   `ProviderUnavailableError`.
7. **Credential non-leakage** — vendor error strings, API keys and URLs with
   embedded tokens appear in **neither** the HTTP response body **nor** the log
   output; `health()` output is credential-free. Extends the existing assertion
   at `test_stage4_instruments_market_data.py:290`.
8. **Idempotency** — the same history range ingested twice produces identical
   row counts and identical values (exercises the four-part unique key).
9. **Look-ahead (NFR-13)** — a vendor payload with `source_published_at` after
   `captured_at`, or naive, is rejected at the evidence boundary.
10. **Rate-limit/backoff** — retry budget is bounded and does not amplify load.
11. **D18 mapping** — a vendor symbol differing from the Atlas symbol resolves to
    the correct UUID; an unmapped vendor symbol fails closed.
12. **Fallback** — with `MARKET_DATA_PROVIDER=fake` the vendor adapter is never
    constructed and no outbound socket is opened.

## E3. Post-deploy validation checklist

Provable only after wiring:

1. Health endpoint reports the real provider source with no credential leakage.
2. Quote and history endpoints return vendor data labelled `DELAYED`, `USD`,
   with an `adjustment_policy` present.
3. Portfolio valuation prices real holdings; unpriced holdings remain visible.
4. Provider outage degrades to `503 PROVIDER_UNAVAILABLE` with intact
   `MISSING_PRICE` / `PROVIDER_UNAVAILABLE` portfolio copy — verified by
   deliberately misconfiguring, not by waiting for a real outage.
5. Research pipeline still completes with `price = None` when quotes are absent.
6. UI shows delayed/EOD framing and D14 non-advice copy on real data.
7. Rate-limit headroom measured against actual portfolio/watchlist read volume.
8. `market_quotes` growth rate measured over 24h against the retention plan.
9. J1–J9 journeys re-run on vendor data.
10. Rollback drill executed (§E4) and timed.
11. Backup/restore drill, per the plan's Stage 13 task list.

## E4. Rollback strategy to FixtureMarketDataProvider

Rollback is already cheap and should be kept that way:

1. **Primary path — configuration only.** Set `MARKET_DATA_PROVIDER=fake` and
   restart. `deps.get_market_data_provider` returns the fixture singleton; no
   code change, no migration, no data deletion. This must remain a **single env
   var flip** — do not add a rollback path requiring redeploy.
2. **Worker parity.** `worker.py` must select its provider through the same
   factory, or a rollback will leave the worker on the wrong provider.
3. **Data left behind.** Vendor rows persist in `market_quotes` and
   `market_price_history`, distinguished by their `source` value. Because
   `source` is part of the history unique key, fixture and vendor rows coexist
   without collision. `get_history` filters by `source`, so a rollback reads
   fixture rows and ignores vendor rows — no cleanup required for correctness.
4. **Labelling.** Rollback must restore the `MARKET_DATA_FIXTURE_NOTE` copy;
   otherwise the UI would present fixture data without the non-production
   warning. This is a D14 correctness issue, so the copy should be driven by the
   provider source label rather than hard-coded.
5. **Schema.** If a D18 migration lands, it must be **additive and
   fixture-compatible** so that rollback never requires a downgrade.
6. **Acceptance for rollback:** the full fixture test suite passes against the
   rolled-back deployment.

---

## Newly discovered blockers

| ID | Severity | Finding |
|---|---|---|
| **PF-01** | High | `MarketDataService` has **no caching and no read-through**, and `portfolio_service`/`watchlist_service`/`instruments` fetch **one quote per row in a loop**. A real vendor turns every portfolio read into N metered calls. Must be addressed before enabling a real provider (§C4). |
| **PF-02** | High | Instrument `upsert` resolves **by symbol**, so a ticker rename creates a second UUID and silently splits user data (§B6). |
| **PF-03** | Medium | `market_quotes` has **no unique constraint** and no retention; append-per-request growth is unbounded (§C2, §C7). |
| **PF-04** | Medium | Quote round-trip is **lossy**: `cadence` collapses to `is_delayed`, and `provider_native_as_of` / `metadata` are discarded, weakening provenance under AGENTS.md (§C3). |
| **PF-05** | Medium | The blanket `except Exception → ProviderUnavailableError` **misclassifies malformed vendor payloads as outages** (§C3). |
| **PF-06** | Medium | `_STALE_AFTER = 7 days` is far looser than 15-minute delayed data and is not configurable (§C3). |
| **PF-07** | Medium | **No deployment configuration exists at all** — no Dockerfile, Railway config or Procfile (§B5). |
| **PF-08** | Low | Register inconsistency: the plan records D9 as open while the supplied decision set closes it (§B1). |
| **PF-09** | Low | History endpoint has **no maximum range** and accepts future dates (§C8). |
| **PF-10** | Low | `worker.py` builds its **own** fixture provider, bypassing the DI factory — provider selection and rollback would not apply to it (§C1, §E4). |
| **PF-11** | Low | `upsert_history` guards with a bare `assert`, which is removed under `python -O`; and it issues one statement per bar (§C2). |
| **PF-12** | Low | `MarketDataStore.latest_quote` is implemented but **never called** — dead surface that a caching design should either use or remove (§C2). |

---

## Stage 13 status

**Stage 13 implementation has NOT started.** This pass created exactly one file,
this document. No production code, test, fixture, schema, migration, PRD, ADR or
product decision was modified. No Alembic 0003 exists. No Massive or Twelve Data
adapter exists. No vendor credentials were added. No real provider API call was
made. D3 remains **provisional/pending commercial confirmation**, and no
additional product decision was closed.
