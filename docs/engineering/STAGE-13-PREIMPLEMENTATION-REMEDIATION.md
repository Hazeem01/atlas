# Stage 13 — Pre-Implementation Remediation

**Date:** 2026-08-28
**Type:** Engineering remediation of the blockers recorded in
`docs/engineering/STAGE-13-PREFLIGHT.md`.

**Stage 13 has NOT started and is NOT authorised.** This pass changed
application, infrastructure, API, frontend and test code to make enabling a
metered market-data provider safe and affordable *when* it is authorised. It did
not enable one.

Explicitly **not** done: no Massive integration, no Twelve Data integration, no
real provider API call, no provider credentials, no production vendor
configuration, no vendor selection or purchase, no real instrument ingestion, no
SEC-filings ingestion, no options or crypto, no Redis, no corporate-actions
engine. No product decision was closed: **D3's vendor remains
preferred/provisional**, and D5, D6, D8, D10, D11, D12 and D16 remain open. The
PRD and ADR-001 are unmodified. **No Alembic migration 0003 was created.**

---

## 1. PF-01 — quote N+1 and metered-provider cost

**Resolved.**

The pre-flight finding was that `portfolio_service`, `watchlist_service` and the
instrument detail route each fetched **one quote per row in a loop**, so a real
vendor would be billed N times per portfolio read.

### Batch capability at the existing abstraction

`MarketDataProvider` (`backend/atlas/modules/market_data/ports.py`) gains one
method alongside the existing four:

```python
def get_quotes(
    self,
    vendor_symbols: Sequence[str],
) -> Mapping[str, ProviderQuote | None]: ...
```

- **Vendor-neutral.** The port still speaks only `vendor_symbol` and normalised
  `Provider*` types. Nothing in the application layer knows whether the vendor
  has a multi-symbol endpoint.
- **Adapters without a batch endpoint stay trivial.** `ports.fanout_quotes`
  composes a batch result from a single-symbol getter and de-duplicates the
  input, so the *contract* is batched even when the transport is not.
- **Protocol preserved.** `MarketDataProvider` remains a `typing.Protocol`;
  adapters still need no inheritance or registration.
- **Semantics preserved.** A key is present for every requested symbol; `None`
  means "no datapoint" and is never a fabricated price; a provider outage raises
  `ProviderUnavailableError` for the whole batch rather than degrading to a page
  of silent `None`s.

### One provider operation per read

`MarketDataService.get_quotes_for_instruments(instruments)` returns
`dict[UUID, QuoteLookup]`, where `QuoteLookup.outcome` is one of `RESOLVED`,
`MISSING` or `PROVIDER_UNAVAILABLE`. It de-duplicates instruments, issues exactly
one provider operation, persists each resolved quote, and — deliberately — does
not raise on an outage, so a portfolio still renders with prices marked missing
instead of failing or inventing values.

- `PortfolioService._build_view` now resolves the whole portfolio in one call.
  `_safe_quote` was deleted; `PRICED` / `MISSING_PRICE` with reason
  `PROVIDER_UNAVAILABLE` or `MISSING_PRICE` is unchanged, as is the
  provider-unavailable valuation note.
- `WatchlistService.list_items` uses the same batch path. `WatchlistService.add`
  keeps the single-quote path, which is correct: it concerns one instrument.
- Instrument detail continues to request one instrument, as permitted.
- `FixtureMarketDataProvider` implements `get_quotes` and remains fully
  compatible; it also exposes `quote_call_count` / `batch_call_count` so cost
  behaviour is testable rather than assumed.

### Caching — evaluation and decision

Batching alone removes the N-per-read multiplier but not the
repeat-request multiplier: two portfolio reads a second apart still bill twice.
A cache is therefore worth having, but only in the simplest form the existing
architecture already supports.

**Decision: a read-through cache over the existing `market_data.market_quotes`
table, disabled by default.**

- **No Redis, no new table, no new process, no new dependency.** The cache is a
  query against a table Atlas already writes on every fetch, using
  `MarketDataStore.latest_quotes(ids, max_age=...)` — which also puts the
  previously dead `latest_quote` surface (PF-12) to work.
- **TTL semantics.** `MARKET_DATA_QUOTE_CACHE_TTL_SECONDS` (0–900, default `0` =
  disabled). A persisted quote is reused when its **`observed_at`** — when Atlas
  learned the price — is within the TTL. It is deliberately *not* keyed on
  `as_of`, so the cache can never widen or misreport the vendor's delay. A cached
  quote's `as_of` always remains the vendor's timestamp.
- **Invalidation semantics.** There is no explicit invalidation, by design.
  Entries expire by age only; every fetch appends a newer row, so the newest row
  inside the TTL always wins. Nothing needs to be evicted, and no stale entry can
  outlive the TTL.
- **Default off.** Today's provider is a free in-process fixture, so caching
  would add staleness for no benefit. The knob exists so enabling a metered
  provider is a configuration change, not a code change.
- **Not speculative.** No circuit breaker, no retry budget, no rate-limit
  accounting was added here: those belong to a real adapter's internals and
  cannot be designed sensibly before the vendor's quotas are known (pre-flight
  §D7).

---

## 2. PF-02 — ticker rename and instrument identity integrity

**Resolved, without inventing a corporate-actions system.**

Previously `SqlAlchemyInstrumentRepository.upsert` resolved the existing row **by
symbol**. A renamed ticker therefore created a *second* instrument with a new
UUID while holdings, watchlist entries, notes, quotes, price history, research
artifacts and Evidence stayed bound to the old UUID — a silent split of a user's
position.

### The new ingestion contract

`InstrumentIngestionRecord` (`modules/instruments/domain/models.py`) is
deliberately **not** an `InstrumentRecord`: an ingestion payload does not get to
assert canonical identity. Its `canonical_id` is the only reliable mapping to an
existing Atlas instrument, and the only thing that authorises a rename.

`InstrumentRepository.upsert_ingested(record, *, allow_create=False)`:

| Input | Behaviour |
|---|---|
| `canonical_id` known | Update that instrument in place, including an authorised rename |
| `canonical_id` absent, symbol known | Update in place; identity is never re-issued |
| `canonical_id` absent, symbol unknown | `InstrumentIdentityUnresolvedError` unless `allow_create` — the record is **quarantined**, because a new listing and a rename are indistinguishable |
| `canonical_id` unknown but symbol owned | `InstrumentIdentityConflictError` — a provider identifier must never become Atlas identity |
| Rename onto a symbol owned by another UUID | `InstrumentIdentityConflictError` |
| Rename with no `canonical_id` | `InstrumentIdentityConflictError` |

`InstrumentService.ingest(record, *, allow_create=False)` is the application
entrypoint; `allow_create` is for authoritative universe loads only (fixture
seeding), never for opportunistic writes on a read path. The legacy
`upsert(InstrumentRecord)` now delegates to the same logic and is **UUID-first**,
so it too fails closed on a symbol collision.

`seed_fixture_instruments` goes through the contract and stays idempotent:
re-seeding updates rows in place and never re-issues a UUID.

### D18 preserved

- The Atlas UUID is canonical and is never re-issued for a known symbol.
- `symbol` is a lookup key, not identity.
- Provider identifiers do not become Atlas identity.
- No foreign key, no schema change, and no existing row data was touched.

### Deliberately out of scope

No rename feed was invented, no merge/split engine was built, and nothing here
claims to solve every future identity problem. What it guarantees is narrower and
verifiable: **ambiguous identity updates fail closed rather than silently
duplicating an instrument.** Resolving a quarantined record remains a deliberate
human/operational act, which is the correct posture until a vendor's
corporate-actions data is actually available (pre-flight §B4/§B6, §D4).

---

## 3. Quote persistence correctness

**Resolved without a migration.**

- **Cadence is no longer lost on the round trip.** `append_quote` returns the
  caller's own value object, so `cadence`, `provider_native_as_of` and provider
  metadata survive the write. Previously the returned quote was rebuilt from
  columns, collapsing cadence to `is_delayed` and discarding the rest.
- **`provider_native_as_of` is preserved** wherever the technical specification
  permits it: end-to-end in the application layer, and on the value returned from
  persistence.
- **Provider metadata is preserved** as `Quote.provider_metadata` for
  provenance/debugging. It is not added to the public API — no response field was
  introduced for it.
- **Reads from storage alone remain honestly lossy.** `latest_quote` /
  `latest_quotes` reconstruct cadence from `is_delayed` and return
  `provider_metadata=None`, because the columns do not exist. This is documented
  in the code rather than papered over. No value is fabricated.
- **Freshness on read is cadence-aware** (`_row_to_quote` passes the cadence),
  so a persisted EOD row is no longer judged against a delayed-quote window.

### Unique constraint / index review

`market_data.market_quotes` has **no unique constraint** and a descending
composite index on `(instrument_id, as_of DESC)`. This is correct for the
remediation: the table is an append-only observation log, so **repeated delayed
observations from the same source at the same or different `as_of` coexist
without conflict**, and "latest" is a query rather than an overwrite. Adding a
unique key would actively break the read-through cache, which needs successive
observations to exist. Verified by test against PostgreSQL.

### Migration decision

**No migration is required, and none was created.** The remediation is fully
supported by the current schema.

A migration would only be needed to make persistence *durably* lossless. If and
when that is wanted, the minimal shape is additive and nullable:

- `market_quotes.cadence TEXT NULL` — store the label instead of re-deriving it.
- `market_quotes.provider_native_as_of TIMESTAMPTZ NULL` — the vendor's own
  exchange timestamp where it differs from its publish time (pre-flight §D8).
- `market_quotes.provider_metadata JSONB NULL` — bounded provenance, with an
  explicit rule that no credential or raw vendor payload may be written to it.

That change is **not** required by anything in this remediation, is additive and
fixture-compatible, and needs human approval plus knowledge of the vendor's
timestamp semantics. Per instruction, it is documented here and **not** written.

---

## 4. Freshness policy (v0.1)

**Resolved.** `_STALE_AFTER = 7 days` was inappropriate for 15-minute delayed
data and is gone.

`modules/market_data/domain/freshness.py` now defines an explicit, cadence-aware
policy with four deterministic states:

| State | Meaning | v0.1 threshold |
|---|---|---|
| `CURRENT` | Delayed-but-expected — within the publication window implied by the cadence | `DELAYED`: 15 min expected delay + 30 min jitter tolerance = 45 min. `EOD`: 24 h |
| `LAGGING` | Older than the intraday window but inside a normal market closure (overnight, weekend, adjacent holiday). Usable, honestly labelled, **not** stale | ≤ 4 days |
| `STALE` | Beyond any expected closure — no longer current delayed/EOD data | > 4 days |
| `MISSING` | No quote at all | — |

- **A 15-minute-delayed quote that is 15 minutes old is `CURRENT`.** Atlas does
  not call data stale merely because it is delayed.
- **Provider unavailability is not a freshness state.** It is an error condition
  on the provider port (`ProviderUnavailableError`), kept deliberately separate
  from a property of a datapoint. The four cases the pre-flight asked to
  distinguish therefore map cleanly: delayed-but-expected → `CURRENT`; stale →
  `STALE`; missing → `MISSING` / `QuoteUnavailableError`; provider unavailable →
  `ProviderUnavailableError` / `QuoteLookup.outcome == "PROVIDER_UNAVAILABLE"`.
- **The public API did not widen.** `QuoteAvailability` remains
  `AVAILABLE | MISSING | STALE`; `CURRENT` and `LAGGING` both collapse to
  `AVAILABLE`.
- **Provider-neutral.** Thresholds are cadence-derived, not vendor-derived. The
  4-day closure allowance is the one calendar assumption, chosen to cover a
  weekend plus one adjacent market holiday without needing an exchange calendar.
- The 4-day allowance means the existing 14-day fixture stale case still
  classifies as `STALE`, so no fixture or existing test needed weakening.

Deterministic tests cover each boundary in both cadences.

---

## 5. Provider error classification

**Resolved.** The blanket `except Exception → ProviderUnavailableError` is
replaced by explicit classification in `MarketDataService._call_provider`.

| Condition | Error | HTTP |
|---|---|---|
| Provider down / refusing / rate-limited | `ProviderUnavailableError` | 503 `PROVIDER_UNAVAILABLE` |
| Timeout or network failure | `ProviderTimeoutError` (subclass of the above, so callers and the 503 mapping are unchanged while logs can distinguish it) | 503 `PROVIDER_UNAVAILABLE` |
| Malformed / un-normalisable payload | `MalformedProviderResponseError` — a **data** fault, not an outage | 502 `PROVIDER_RESPONSE_INVALID` |
| Instrument not covered by the provider | `InstrumentNotSupportedByProviderError` | 404 `UNSUPPORTED_INSTRUMENT` |
| Provider covered it but has no datapoint | `QuoteUnavailableError` / `HistoryUnavailableError` (unchanged) | 404 `NO_DATA` |

Safety properties:

- All provider errors derive from `MarketDataProviderError` and carry a **fixed
  `safe_message`** defined in the domain. No subclass accepts vendor-supplied
  text, so a payload, URL or credential cannot become a response body.
- Logs record the exception **type name** and the number of instruments in the
  failing call — never the exception message, never the payload.
- An unclassifiable fault still degrades to `ProviderUnavailableError`, so
  behaviour stays deterministic and closed by default.
- No fabricated price is produced on any path.

---

## 6. Worker provider construction (PF-10)

**Resolved.** `backend/atlas/infrastructure/market_data/factory.py` is now the
single provider-selection boundary:

```python
def create_market_data_provider(settings: Settings) -> MarketDataProvider
```

- `api/deps.get_market_data_provider` calls it and maps
  `UnsupportedMarketDataProviderError` to `503 PROVIDER_UNAVAILABLE`; its return
  annotation is widened from the concrete fixture class to the
  `MarketDataProvider` protocol.
- `worker.build_pipeline` calls the same factory instead of constructing its own
  `FixtureMarketDataProvider()`, and applies the same cache TTL setting. A
  configuration-only rollback now applies to the worker too.
- Selection remains **fail-closed**: an unrecognised `MARKET_DATA_PROVIDER`
  raises rather than guessing a vendor or silently falling back to fixtures.
- The process-wide fixture instance moved into the factory, so
  `get_fixture_provider_for_tests()` and the worker observe the same adapter and
  the fail-closed test toggle still works everywhere.
- **No vendor code was added.** The fixture provider continues to work unchanged.

---

## 7. Fixture labelling

**Resolved, driven by provider metadata rather than by hard-coded UI copy.**

- `ProviderHealth` gains `is_production: bool = False` — the adapter's own
  declaration. `FixtureMarketDataProvider` always reports `False`, including when
  fail-closed.
- `MarketDataService.provider_info()` returns `MarketDataProviderInfo` with
  `source`, `healthy`, `is_production` and `non_production_notice`. The notice is
  populated **only** while the provider declares itself non-production.
- The instrument detail response carries `market_data_provider`
  (`source`, `is_production`, `non_production_notice`). No credential is exposed.
- Frontend: `MARKET_DATA_FIXTURE_NOTE` is **deleted** from `lib/framing.ts`, and
  the fixture sentence in `FRAMING_WITH_DATA` is replaced with provider-neutral
  wording. `nonProductionDataNotice(provider)` in `lib/instruments/display.ts`
  returns the server notice, a generic fallback, or `null` for a production
  provider. The instrument page renders it only when present.

Consequences:

- Fixture data remains visibly labelled as non-production.
- A future real provider **cannot inherit** the fixture warning: it reports
  `is_production=True` and the notice disappears with no UI change.
- Rollback to `FixtureMarketDataProvider` automatically **restores** the warning —
  it can no longer be forgotten, which was a D14 correctness risk.
- **No provider name is hard-coded in the UI.** A frontend test asserts that no
  source file contains `fixture-dev`.

The notice wording avoids the words "live" and "real-time" because API responses
are asserted to contain neither; cadence labelling already carries that meaning,
and the frontend `LIVE → Delayed` downgrade guard is untouched.

---

## 8. D9 documentation correction

`docs/engineering/IMPLEMENTATION-PLAN-v0.1.md` §"Gating status" recorded "**D9
remains open**". That was stale.

**D9 is CLOSED: email/password authentication with Atlas-managed sessions for
v0.1.** The correction is **additive** — a dated correction paragraph in the
gating-status section plus a changelog entry. Historical changelog snapshots were
**not** rewritten, and the Product Owner decision register
(`docs/decisions/PRODUCT-OWNER-DECISIONS.md`) remains authoritative for decision
status. Production market-data wiring is gated on the D3 display-entitlement
confirmation, not on D9.

No other decision status was changed anywhere.

---

## 9. Migration decision

**No migration was created. None is required.**

| Change | Schema impact |
|---|---|
| Batch quotes | None — application/port only |
| Read-through cache | None — queries existing `market_quotes` |
| Identity/ingestion contract | None — write-path logic only; no FK, no column, no data rewrite |
| Quote provenance round trip | None — in-memory value object |
| Freshness policy | None — computed |
| Error classification | None |
| Worker/API factory | None |
| Fixture labelling | None |

The only migration that could follow from this work is the optional additive
`market_quotes` provenance columns described in §3. It is **not** needed, was
**not** written, and would require human approval and vendor timestamp semantics
first.

---

## 10. Tests

44 new backend tests; 4 new/updated frontend tests. All fixture-backed; no
outbound call, no credential.

**`backend/tests/unit/test_stage13_preflight_remediation.py` (32)**

1. Batch retrieval: 25 instruments → exactly one provider operation, zero
   single-symbol calls.
2. Batch de-duplication, and `MISSING` preserved with no fabricated price.
3. Provider outage → every entry `PROVIDER_UNAVAILABLE`, all quotes `None`.
4. Fixture provider satisfies the batch contract (missing symbol stays `None`).
5. **Portfolio N+1 prevention:** 30 holdings → 1 batch call, 0 per-holding calls,
   all holdings `PRICED`.
6. **Watchlist batching:** 12 entries → 1 batch call, 0 per-entry calls.
7. Read-through cache prevents re-billing; expires on `observed_at`; disabled by
   default.
8. Quote provenance: cadence, `provider_native_as_of` and metadata survive
   persistence; metadata contains nothing credential-shaped.
9. Freshness: delayed-at-expected-delay is `CURRENT`; `CURRENT`/`LAGGING`/
   `STALE`/`MISSING` boundaries; EOD previous session is `CURRENT`; 14-day-old
   quote stays `STALE` in both cadences.
10. Error classification: 8 parametrised cases; malformed is **not** an outage
    and leaks no payload text; timeout still reads as unavailable to callers;
    missing data stays distinct from provider faults.
11. Worker/API share one provider boundary; `build_pipeline` does not construct
    its own provider; unknown provider name fails closed.
12. Fixture labelling: fixture declares non-production; a production-shaped
    provider gets **no** notice; a fail-closed fixture is still labelled.

**`backend/tests/integration/test_stage13_instrument_identity.py` (8)**

Known symbol updates in place with a stable UUID; unknown symbol without a
canonical id is quarantined; **a bare renamed ticker cannot split identity**;
an authorised rename moves the symbol and keeps market history attached to the
canonical UUID; rename onto an occupied symbol fails closed; an unknown
provider-supplied id for an owned symbol is rejected; legacy `upsert` resolves by
UUID not symbol; re-seeding is idempotent on a non-empty database.

**`backend/tests/integration/test_stage13_quote_persistence.py` (4)**

Repeated delayed observations from one source coexist; `append_quote` returns
provenance the columns cannot hold (and read-back is honestly lossy);
`latest_quotes` batches and honours the TTL; instrument detail labels the
non-production provider and exposes no secret.

**Frontend** — `lib/instruments/display.test.ts` gains four cases for
`nonProductionDataNotice` (server notice, blank fallback, production ⇒ no
warning even with a stale notice, absent metadata); `lib/framing.test.ts` swaps
the deleted-constant assertion for a provider-metadata assertion and adds an
audit that no frontend source file hard-codes a provider name.

**Stage 0–12.1 regressions:** all pre-existing tests pass unmodified except the
two frontend framing assertions that referenced the deliberately removed
constant. No assertion was weakened.

---

## 11. Validation performed

| Check | Result |
|---|---|
| `ruff check atlas tests` | pass |
| `ruff format --check atlas tests` | pass (177 files) |
| `mypy atlas` (strict) | pass (136 files) |
| `pytest` | **430 passed** |
| ESLint (`next lint`) | pass, no warnings |
| `tsc --noEmit` | pass |
| Frontend unit tests | **65 passed** |
| `next build` | pass |
| `alembic current` / `alembic heads` | single head, unchanged (`0002_stage2_research_foundation`) |
| `docker compose config` | valid |

Database states: the integration suite runs against a migrated PostgreSQL
database inside per-test rolled-back transactions, and the identity/seed tests
assert idempotency against a **non-empty** database explicitly (re-seed over
existing rows, unique per-test symbols so the suite is order-independent).

---

## 12. Residual risks

1. **Vendor batch endpoint unknown.** `get_quotes` is the right contract either
   way, but whether a real vendor charges once or N times for a batch is
   commercially unresolved (pre-flight §D7). If it charges per symbol, the cache
   TTL becomes the primary cost lever.
2. **Cache is per-database, not per-request-coherent across replicas.** That is
   fine — it is a Postgres read — but it does mean cache hits depend on write
   traffic, and a cold table serves no hits.
3. **Quote provenance is not durable.** Cadence, `provider_native_as_of` and
   metadata survive within a process but not into storage. Until the §3 migration
   lands, historical audit of a persisted quote is limited to
   `is_delayed`.
4. **`availability` is still recomputed on read** against the current clock, so a
   persisted row can change classification over time. Correct for display,
   still surprising for audit.
5. **A `STALE` quote with a price is still reported `PRICED`** by
   `portfolio_service._pricing_status`. Unchanged here deliberately — altering it
   changes user-visible portfolio semantics and needs a product decision.
6. **Quarantine has no operator surface.** Rejected ingestion records raise
   typed errors; there is no queue, review UI or alert. Adequate while the only
   ingestion path is fixture seeding, inadequate for a real feed.
7. **Rename detection still depends on someone supplying the canonical id.**
   Atlas now refuses to guess, which is the safe failure, but it cannot yet
   *resolve* a genuine rename automatically.
8. **Freshness closure allowance is calendar-naive.** Four days covers a weekend
   plus one holiday without an exchange calendar; an unusually long closure would
   read as `STALE`.
9. **No timeouts, retries or circuit breaking exist yet** in the market-data
   path, because there is still no outbound call. These belong inside a real
   adapter and remain Stage 13 work.
10. **History ingestion still writes one statement per bar** and the history
    endpoint still has no maximum range or future-date rejection (PF-09, PF-11
    partially open) — acceptable for 90 fixture days, not for vendor backfill.
11. **No deployment configuration exists** (PF-07): no Dockerfile, Railway config
    or Procfile. Untouched by this pass.

## 13. Unresolved product decisions

- **D3 vendor** — Massive remains preferred/**provisional pending commercial
  display-entitlement confirmation**. Unchanged here.
- **D5, D6, D8, D10, D11, D12, D16** — open. Unchanged here.
- Whether to apply the optional `market_quotes` provenance migration (§3).
- Whether the D18 provider-identifier mapping table lands before or after Stage 13
  (pre-flight §B3).
- Ticker-rename operational policy: who resolves a quarantined record, and on
  what evidence (pre-flight §B4).
- Whether a `STALE`-but-priced holding should keep reporting `PRICED` (§12.5).
- Whether SEC ingestion is a separate stage from the market-data adapter
  (pre-flight §C6 recommendation).
