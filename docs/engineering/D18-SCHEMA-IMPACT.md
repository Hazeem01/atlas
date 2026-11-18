# D18 — Canonical Instrument Identifier: Schema-Impact Assessment

**Status:** Assessment only. **No implementation, no migration, no production code change was performed by this pass.**
**Date:** 2026-08-28
**Author:** Atlas Tech Lead (AI assistant; not an autonomous product owner)
**Decision assessed:** D18, formally approved 2026-08-28
**Related:** `docs/decisions/PRODUCT-OWNER-DECISIONS.md`, `docs/architecture/TECHNICAL-SPECIFICATION-v0.1.md` §6/§7/§14, `docs/engineering/IMPLEMENTATION-PLAN-v0.1.md`, `docs/engineering/MARKET-DATA-VENDOR-EVALUATION.md`

## D18 as approved

> Atlas uses an internal UUID as the canonical instrument identity. Instrument identity metadata includes instrument type, venue where applicable, and symbol. Provider-specific identifiers are separate mappings and must not replace the Atlas UUID. The model must remain extensible to options, crypto and future instrument classes.

## Scope boundaries honoured by this document

- EQUITY and ETF remain the only v0.1 user-facing instrument types.
- Options and crypto remain out of v0.1 and are **not** implemented here; only structural extensibility is assessed.
- No additional market-data provider is selected. D3 remains Alpaca-preferred/provisional.
- D3, D4, D7, D9, D14 and D17 are unchanged by this document.
- PRD and ADR-001 are unmodified.
- Stage 13 is not started.

## Headline finding

**The existing Stage 2 schema already satisfies the load-bearing half of D18.** `instruments.instruments.id` is a surrogate UUID primary key; every one of the seven referencing tables uses that UUID as its foreign key; no vendor identifier is stored as a key anywhere; and `instrument_type` is deliberately open `TEXT` rather than a closed database enum, with an integration test that actively guards that property.

D18 therefore requires **no rewrite of instrument identity** and **no data migration of existing rows**. Three genuine gaps remain, and all three are additive:

1. **Uniqueness is scoped to symbol alone.** `uq_instruments_symbol` is a global unique constraint on `symbol`. That is correct for US equities and ETFs and incorrect for options and crypto, where a bare ticker is not unique.
2. **Venue is not modelled as identity.** `exchange` exists but is nullable free text, is not part of any constraint, and has no vocabulary.
3. **Provider identifiers do not exist as a mapping.** The market-data port takes `vendor_symbol` and the service passes `instrument.symbol` directly, so the code silently assumes *Atlas symbol == vendor symbol*. D18 requires that assumption to become an explicit mapping.

---

## 1. Current instruments table / model

`backend/atlas/infrastructure/persistence/models/instruments.py`, created by `backend/alembic/versions/0002_stage2_research_foundation.py` in schema `instruments`.

```20:47:backend/atlas/infrastructure/persistence/models/instruments.py
class Instrument(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Canonical instrument identity. Vendor ids are never the primary key."""

    __tablename__ = "instruments"
    __table_args__ = (
        UniqueConstraint("symbol", name="uq_instruments_symbol"),
        CheckConstraint("currency = 'USD'", name="currency_usd"),
        CheckConstraint("symbol = upper(symbol)", name="symbol_uppercase"),
        {"schema": "instruments"},
    )

    symbol: Mapped[str] = mapped_column(Text, nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    instrument_type: Mapped[str] = mapped_column(Text, nullable=False)
    exchange: Mapped[str | None] = mapped_column(Text, nullable=True)
```

`id` comes from `UUIDPrimaryKeyMixin` (`Uuid(as_uuid=True)`, Python `uuid4` default, `gen_random_uuid()` server default). `currency` is `CHAR(3)` pinned to `USD`, `is_active` is boolean, `profile_json` is nullable `JSONB`. `TimestampMixin` supplies `created_at` / `updated_at` as timezone-aware.

The domain projection is `InstrumentRecord` in `backend/atlas/modules/instruments/domain/models.py` — a frozen slots dataclass mirroring those fields, whose docstring already flags D18 as open and describes uppercase-ticker uniqueness as "a temporary database convention".

Instrument type is **not** a Python `Enum` and **not** a Postgres enum. `backend/atlas/modules/instruments/domain/instrument_type.py` holds string constants plus `V0_1_ENABLED_INSTRUMENT_TYPES = {EQUITY, ETF}` and `RESERVED_FUTURE_INSTRUMENT_TYPES = {OPTION, CRYPTO}`, enforced in the application layer by `require_enabled_instrument_type`. **This is the single most D18-compatible thing in the codebase and must be preserved.**

## 2. Current unique constraints

On instruments:

| Constraint | Definition | D18 verdict |
| --- | --- | --- |
| `pk_instruments` | primary key `(id)` | Correct and canonical. Keep unchanged. |
| `uq_instruments_symbol` | unique `(symbol)`, global | Correct for EQUITY/ETF, wrong for options/crypto. Must be narrowed. |
| `ck_instruments_currency_usd` | `currency = 'USD'` | Unrelated to D18; a crypto or non-USD class would need it relaxed, which is out of v0.1 scope. |
| `ck_instruments_symbol_uppercase` | `symbol = upper(symbol)` | Safe for tickers; would need review for case-sensitive crypto pair notations. Out of v0.1 scope. |

There is no length constraint on `symbol` in the database. The effective 32-character limit exists only in `InstrumentService` and in the API request models. That is a pre-existing inconsistency, not a D18 regression, but the migration is a natural moment to note it.

Note the ORM/migration constraint-name discrepancy: the ORM declares `currency_usd` / `symbol_uppercase` while the migration emits `ck_instruments_currency_usd` / `ck_instruments_symbol_uppercase`. Any migration that drops or recreates these constraints must use the **database** names, not the ORM short forms. This is a concrete migration-authoring trap.

## 3. Current foreign keys referencing instruments

Seven, all UUID references to `instruments.instruments.id`. **No table denormalises `symbol`.** This is the reason D18 costs so little.

| Table | Column | On delete | Indexed | Nullable |
| --- | --- | --- | --- | --- |
| `portfolio.holdings` | `instrument_id` | RESTRICT | yes | no |
| `watchlist.watchlist_items` | `instrument_id` | RESTRICT | yes | no |
| `market_data.market_quotes` | `instrument_id` | RESTRICT | via composite | no |
| `market_data.market_price_history` | `instrument_id` | RESTRICT | yes | no |
| `research.research_artifacts` | `instrument_id` | RESTRICT | yes | no |
| `evidence.evidence` | `instrument_id` | **SET NULL** | yes | **yes** |
| `notes.notes` | `instrument_id` | RESTRICT | yes | no |

`jobs.jobs` has no instrument foreign key; instrument references travel inside the `payload` JSONB. That payload is the one place an instrument reference is **not** protected by referential integrity, and it is worth confirming during implementation that job payloads carry the UUID rather than the symbol.

**Consequence for D18: zero foreign keys change.** No table needs a new column, no data needs rewriting, and no `ON DELETE` behaviour needs revisiting.

## 4. Current symbol assumptions throughout the codebase

Symbol is the human-facing key at every boundary, and the UUID is the internal key everywhere below the application service. The single crossing point is `InstrumentService.get_by_id_or_symbol`:

```45:54:backend/atlas/application/instrument_service.py
    def get_by_id_or_symbol(self, id_or_symbol: str) -> InstrumentRecord:
        """Resolve UUID or ticker. Unknown → InstrumentNotFoundError."""
        key = id_or_symbol.strip()
        if not key or "\x00" in key:
            raise InstrumentNotFoundError(id_or_symbol)
        try:
            return self.get_by_id(UUID(key))
        except (ValueError, InstrumentNotFoundError):
            pass
        return self.get_by_symbol(key)
```

That a single well-named function is the *only* resolution path is a significant asset: it is where an eventual venue-qualified or class-qualified identifier syntax would be parsed, without touching any caller.

Assumptions in force today:

- **Symbol is globally unique and resolvable without qualification.** Every API route uses a `{id_or_symbol}` path parameter — instruments, market-data quote/history, notes, research, watchlist delete.
- **Symbol is the upsert key.** `SqlAlchemyInstrumentRepository.upsert` resolves the existing row by symbol, so a symbol change is not expressible through the repository at all; a ticker rename would create a second instrument. This is a real pre-existing correctness gap that D18 makes visible, though closing it is not strictly required by D18.
- **Uppercase normalisation is duplicated** in the repository, the service, the fixture lookups, the seed and the frontend portfolio form.
- **Request bodies accept exactly one of `instrument_id` or `symbol`** (`AddHoldingRequest`, watchlist add), with a `max_length=32` on symbol.

## 5. Current fixture-provider assumptions

All fixture infrastructure is keyed on symbol strings and none of it constructs identity:

- `backend/atlas/infrastructure/market_data/fixture_universe.py` — seven `FixtureInstrument` records (`AAPL`, `MSFT`, `SPY`, `VTI`, plus deliberately degenerate `ZZNQ`/`ZZNH`/`ZZST`), each carrying `exchange` values `NASDAQ` / `NYSEARCA`. Lookup is a linear scan on uppercased symbol.
- `backend/atlas/infrastructure/market_data/fake_provider.py` — `_BASE_PRICES` keyed by symbol; `get_quote(vendor_symbol)` / `get_price_history(vendor_symbol, ...)` uppercase then scan.
- `backend/atlas/infrastructure/research/fixture_corpus.py` — snippets keyed by symbol; `source_url`s embed the symbol (`fixture://instruments/AAPL/profile`).
- `backend/atlas/infrastructure/research/fixture_provider.py` — includes `context.facts.symbol` in the SHA-256 `input_digest`.
- `backend/atlas/infrastructure/instruments/seed.py` — `seed_fixture_instruments` looks up by symbol to preserve the existing UUID across re-seeds (idempotency depends on symbol).

**Impact:** the fixture `exchange` values `NASDAQ` and `NYSEARCA` are display names, not MIC codes. If venue is formalised as an ISO 10383 MIC, the fixture universe needs a venue value added (`XNAS` / `ARCX`), which is a fixture edit, not a schema concern. The research fixture `input_digest` is symbol-derived; changing what goes into that digest would invalidate cached artifacts, so **the digest input must not be changed by the D18 migration**.

## 6. Market-data provider identifier assumptions

The port is explicitly vendor-symbol-shaped:

```35:46:backend/atlas/modules/market_data/ports.py
    def get_quote(self, vendor_symbol: str) -> ProviderQuote | None:
        """Latest delayed/EOD quote, or None when missing (never fabricate)."""
        ...
    def get_price_history(
        self, vendor_symbol: str, start: date, end: date,
    ) -> list[ProviderBar] | None:
```

and the service supplies the Atlas symbol as the vendor symbol:

```53:57:backend/atlas/application/market_data_service.py
    def get_quote_for_instrument(self, instrument: InstrumentRecord) -> Quote:
        try:
            provider_quote = self._provider.get_quote(instrument.symbol)
```

`MarketDataStore`, by contrast, is entirely UUID-based. So the vendor/canonical boundary is already in exactly one place — `MarketDataService` — and that is where the provider-identifier mapping should be resolved.

**This is the assumption D18 explicitly overturns.** Alpaca's delayed SIP symbology happens to be close to plain US tickers today, which is why the shortcut has been survivable; it will not survive a second provider, a corporate action that changes a ticker, or any non-equity class. Note that the port signature itself is fine and **should not change** — `vendor_symbol: str` is the right shape. What changes is *how the caller obtains that string*: a mapping lookup instead of `instrument.symbol`.

## 7. Impact on watchlist

**Schema impact: none.** `watchlist.watchlist_items` holds `(user_id, instrument_id)` with a unique constraint on the pair; both are UUIDs.

Behavioural surface: `AddToWatchlistRequest` accepts `instrument_id` **or** `symbol`; `DELETE /api/v1/watchlist/items/{id_or_symbol}` resolves through the shared service. The frontend membership check in `apps/web/lib/watchlist/helpers.ts` compares on either id or uppercased symbol. All of that continues to work unchanged, because `get_by_id_or_symbol` remains the resolver. If a venue-qualified identifier syntax is ever introduced, this is a read-only consumer of it.

## 8. Impact on portfolio / holdings

**Schema impact: none.** `portfolio.holdings` uses `(portfolio_id, instrument_id)` unique, `instrument_id` FK RESTRICT.

Two things to note rather than change:

- `AddHoldingRequest` mirrors the watchlist exactly-one-of pattern, and the frontend uppercases client-side before submit (`apps/web/app/portfolio/page.tsx`).
- Holdings are the place where a **ticker rename** would do real damage under the current symbol-as-upsert-key behaviour: a renamed ticker re-seeded as a new instrument would split a user's position across two rows. D18 does not require fixing this, but a provider-mapping table plus a symbol-history capability is the eventual fix, and the assessment should not pretend the risk is absent.
- The calculation kernel (`atlas.calculation`) takes no instrument identity at all beyond the UUID passed through; it is untouched.

## 9. Impact on Evidence

**Schema impact: none.** `evidence.evidence.instrument_id` is nullable with `ON DELETE SET NULL`, deliberately, so Evidence can exist without or outlive an instrument.

The Stage 12.1 temporal invariant (`source_published_at <= captured_at`) is orthogonal to identity and is unaffected. The one D18-relevant observation is provenance semantics: Evidence records provenance about *an instrument*, and if instrument identity were ever re-pointed (merge, rename, split), historical Evidence would silently re-attribute. **Any future instrument-merge capability must be treated as an Evidence-provenance question, not just a foreign-key question.** No such capability exists today and none should be introduced by the D18 migration.

## 10. Impact on research artifacts

**Schema impact: none.** `research.research_artifacts.instrument_id` is a non-null RESTRICT FK; `research_artifact_evidence` is a composite-PK join table with no instrument reference of its own.

The live coupling is the `input_digest`, computed in `fixture_provider.py` over a payload that includes `"symbol": context.facts.symbol`. Provided the migration does not alter what is fed into that digest, existing artifacts remain valid and reproducible. Adding a venue column to `instruments` does not change the digest unless someone adds venue to the digest payload — **which this assessment recommends against for v0.1**, because it would invalidate every existing artifact for no product benefit.

## 11. Impact on frontend routing / search

The route is `apps/web/app/instruments/[symbol]/page.tsx` and every link is built with `encodeURIComponent(symbol)` from `app/instruments/page.tsx`, `app/watchlist/page.tsx`, `app/page.tsx` and `app/portfolio/page.tsx`.

`apps/web/lib/api/instruments.ts` already types the instrument type openly:

```
export type InstrumentType = "EQUITY" | "ETF" | string;
```

which is the frontend mirror of the open-TEXT column and is already D18-shaped.

Three constraints on any change here:

1. Because the API path parameter is `{id_or_symbol}`, the frontend can already route by UUID today. **No frontend change is required by D18.**
2. Three frontend tests read the literal path `app/instruments/[symbol]/page.tsx` as a source-text fixture (`lib/a11y.test.ts`, `lib/security.test.ts`, `lib/research/display.test.ts`). **Renaming that route directory breaks three tests** — so if a future change moves to `[instrumentId]`, those fixtures must be updated in the same commit.
3. `fetchHistory` on the instrument page still passes the raw route param rather than the server-canonicalised `detail.symbol`. Minor pre-existing inconsistency; worth tidying whenever that file is next touched, not part of D18.

## 12. How venue should be represented

**Recommendation: add a dedicated `venue_mic` column holding an ISO 10383 Market Identifier Code, nullable, and retain `exchange` as the human-readable display name.**

Rationale:

- ISO 10383 is the only stable, vendor-neutral venue vocabulary. Free-text `NASDAQ` / `NYSEARCA` is a display string that varies by vendor and cannot be used in a uniqueness constraint.
- Venue is **"where applicable"** in D18's own wording. For a US common stock the meaningful venue is the listing venue; for an ETF it is the primary listing venue; for crypto there may be no venue at all, or an exchange that is not a MIC. Nullable is therefore correct, and nullability must be handled explicitly in any uniqueness expression (see §15).
- Keeping `exchange` avoids a display regression on `InstrumentDetailResponse.exchange` and avoids touching the frontend.

**Do not** make venue non-null, and **do not** back-fill it by guessing. The fixture universe can be given accurate MICs (`XNAS`, `ARCX`) because those are fixtures we author; real instruments must get venue from the provider or stay `NULL`. Fabricating venue would violate the same honesty principle that governs prices.

## 13. How provider-specific identifiers should be represented

**Recommendation: a separate mapping table, never a column on `instruments`.**

A column would be wrong for four reasons: it is one-to-many across providers; it is one-to-many over time (vendors re-map symbols after corporate actions); it would tempt code to treat the vendor string as identity, which D18 explicitly forbids; and it would force a schema change per provider added.

The mapping should record: the provider key, the provider's symbol, optionally the provider's own opaque identifier, whether the mapping is the primary one for that provider, and a validity window so a re-mapping is an append rather than a destructive update. `profile_json` must **not** be used for this — JSONB cannot carry the uniqueness guarantees that stop two instruments claiming the same vendor symbol.

## 14. Is a separate instrument-provider mapping table required?

**Yes — required by D18 as approved,** since "provider-specific identifiers are separate mappings" is explicit decision text rather than an inference.

However, an important sequencing judgement: **the table should be created now and left empty for v0.1.** No production provider adapter exists (D3 Alpaca is provisional and licensing-blocked), and `FixtureMarketDataProvider` needs no mapping because fixtures are authored to match. Creating the structure now means the eventual Alpaca adapter — if licensing is confirmed — lands as an adapter plus rows, with no migration under time pressure. Populating it now would mean inventing vendor symbology for a vendor we are not licensed to use.

The resolution rule for v0.1 should be: **look up the mapping; if absent, fall back to `instrument.symbol` and record that the fallback was used.** That keeps every existing test green while making the assumption explicit rather than invisible.

## 15. Recommended schema

Additive only. No column is dropped, no data is rewritten.

### 15.1 `instruments.instruments` — modify

```sql
ALTER TABLE instruments.instruments
    ADD COLUMN venue_mic CHAR(4) NULL;

ALTER TABLE instruments.instruments
    ADD CONSTRAINT ck_instruments_venue_mic_uppercase
        CHECK (venue_mic IS NULL OR venue_mic = upper(venue_mic));

-- Replace the global symbol constraint with a class/venue-scoped identity key.
ALTER TABLE instruments.instruments
    DROP CONSTRAINT uq_instruments_symbol;

CREATE UNIQUE INDEX uq_instruments_identity
    ON instruments.instruments (instrument_type, coalesce(venue_mic, ''), symbol);

-- Preserve the v0.1 guarantee that a bare ticker resolves to exactly one
-- user-facing instrument. Scoped so future OPTION/CRYPTO rows are unaffected.
CREATE UNIQUE INDEX uq_instruments_v0_1_symbol
    ON instruments.instruments (symbol)
    WHERE instrument_type IN ('EQUITY', 'ETF');
```

The `coalesce(venue_mic, '')` expression is deliberate: a plain multi-column unique index would treat `NULL` venues as distinct and permit unlimited duplicates. (Postgres 15's `UNIQUE NULLS NOT DISTINCT` is the alternative; the expression index is chosen because it does not pin a minimum server version.)

The partial index `uq_instruments_v0_1_symbol` is what makes this migration safe: `get_by_id_or_symbol` keeps its current single-answer guarantee for exactly the two types v0.1 exposes, while the identity key generalises. Deciding whether that partial index should also require `is_active` is left open — see §20.

`instrument_type` stays `TEXT`. **It must not become an enum**, and `backend/tests/integration/test_schema.py::test_instrument_type_is_open_text_not_enum` should be left in place as the guard.

### 15.2 `instruments.instrument_provider_identifiers` — new, created empty

| Column | Type | Notes |
| --- | --- | --- |
| `id` | `uuid` PK | `gen_random_uuid()` |
| `instrument_id` | `uuid` NOT NULL | FK → `instruments.instruments.id`, `ON DELETE CASCADE` |
| `provider` | `text` NOT NULL | e.g. `FIXTURE`, later `ALPACA`. Uppercase check. |
| `provider_symbol` | `text` NOT NULL | The vendor's symbol string |
| `provider_instrument_id` | `text` NULL | Vendor's opaque id where one exists |
| `is_primary` | `boolean` NOT NULL default `true` | One primary mapping per (instrument, provider) |
| `valid_from` | `timestamptz` NOT NULL default `now()` | Re-mappings append |
| `valid_to` | `timestamptz` NULL | `NULL` = currently active |
| `created_at` / `updated_at` | `timestamptz` | `TimestampMixin` |

Constraints:

- `uq_ipi_provider_symbol_active` — unique `(provider, provider_symbol)` `WHERE valid_to IS NULL`. Stops two instruments claiming one vendor symbol concurrently.
- `uq_ipi_instrument_provider_primary` — unique `(instrument_id, provider)` `WHERE is_primary AND valid_to IS NULL`.
- `ix_ipi_instrument_id` — index for the resolution path.
- `ck_ipi_validity` — `valid_to IS NULL OR valid_to > valid_from`.

`ON DELETE CASCADE` is correct here (unlike everywhere else, which is RESTRICT) because a mapping has no meaning without its instrument and carries no user data.

### 15.3 Extensibility to options and crypto — structural only

Nothing class-specific is added. The extensibility claim rests on: an open `TEXT` type column; identity uniqueness scoped by `(type, venue, symbol)` so an option contract symbol under a different type cannot collide with an equity ticker; a nullable venue for classes without one; and `profile_json` for non-identity class attributes. Option-specific fields (underlying, strike, expiry, right) would be a **later** table keyed by `instrument_id`, and **must not be added now**.

## 16. Required Alembic migration

**Not written by this pass.** Proposed shape when authorised:

- Revision `0003_d18_instrument_identity`, `down_revision = "0002_stage2_research_foundation"`. Single head must be preserved.
- **Upgrade:** add `venue_mic` + its check → create `instruments.instrument_provider_identifiers` with its FK, partial unique indexes and check → drop `uq_instruments_symbol` **by its database name** → create `uq_instruments_identity` and `uq_instruments_v0_1_symbol`.
- Ordering matters: create the replacement partial unique index in the same transaction as the drop, so no window exists in which duplicate tickers are insertable.
- Both new unique indexes are expression/partial indexes, so they must be created with `op.execute(...)` raw SQL — Alembic's `create_index` helper cannot express `coalesce(...)` or the `WHERE` clause cleanly. There is precedent: `0002` already uses `op.execute` for the `DESC` market-quotes index.
- **Downgrade:** drop both new indexes, restore `uq_instruments_symbol`, drop the mapping table, drop `venue_mic` and its check — exact reverse order. The downgrade restoring a global unique constraint will fail if any non-EQUITY/ETF rows exist by then; that is acceptable and should be documented in the migration docstring rather than papered over.
- **No data migration.** `venue_mic` stays `NULL` for all existing rows. The mapping table is created empty. Existing symbols already satisfy the new identity key because they are all EQUITY/ETF with distinct symbols.
- The fixture seed may separately set fixture MICs (`XNAS` for AAPL/MSFT/ZZ*, `ARCX` for SPY/VTI) — that is a **seed** change, not a migration, and only fixture rows are affected.

## 17. Backwards-compatibility considerations

| Concern | Assessment |
| --- | --- |
| Existing rows | All seven fixture instruments are EQUITY/ETF with unique symbols; they satisfy both new indexes with `venue_mic = NULL`. No back-fill. |
| Foreign keys | Unchanged. No referencing table is touched. |
| API contract | Unchanged. `{id_or_symbol}` still resolves. `venue_mic` may be added to `InstrumentDetailResponse` as an **optional additive field**, or omitted entirely for v0.1. |
| Frontend | No change required. `InstrumentType` is already an open union. Route stays `[symbol]`. |
| Ticker resolution | Preserved for EQUITY/ETF by the partial index. |
| Provider path | Unchanged in behaviour if the mapping lookup falls back to `instrument.symbol` when no row exists — which is the entire v0.1 state. |
| Research `input_digest` | Unchanged **provided venue is not added to the digest payload**. Adding it would invalidate every stored artifact. |
| Seed idempotency | `seed_fixture_instruments` resolves by symbol and preserves UUIDs; still correct, since fixture symbols stay unique within EQUITY/ETF. |
| Rollback | Downgrade is clean while only EQUITY/ETF rows exist. |

## 18. Test changes required

Additions (none of these exist yet):

- `test_schema.py` — assert `venue_mic` exists and is nullable; assert `instruments.instrument_provider_identifiers` exists with the expected constraints; assert `uq_instruments_identity` and `uq_instruments_v0_1_symbol` exist.
- A negative test: two EQUITY rows with the same symbol are rejected.
- A positive extensibility test (structural, not a product feature): an `OPTION`-typed row sharing a symbol with an existing EQUITY row is **insertable**, proving the identity key generalises. This mirrors the existing `test_future_instrument_class_persistable` / `test_future_classes_structurally_representable` pattern and must remain a persistence-layer test only — it must not go through the application layer, which correctly rejects OPTION.
- Mapping-table tests: two active mappings for one `(provider, provider_symbol)` rejected; two primaries per `(instrument, provider)` rejected; a superseded mapping (`valid_to` set) permits a new one; `ON DELETE CASCADE` verified.
- A resolution test proving the market-data path falls back to `instrument.symbol` when no mapping row exists.
- Clean-migration test re-pinned from `0002_stage2_research_foundation` to `0003_d18_instrument_identity`, plus a downgrade test.

Must be preserved unchanged:

- `test_instrument_type_is_open_text_not_enum` — the D18 guard.
- `test_instrument_type.py` — EQUITY/ETF only; OPTION/CRYPTO rejected at the application layer. **D18 does not enable them.**

Expected to need no change: all watchlist, portfolio, notes, research, evidence, journey, security, performance and acceptance suites, and all 60 frontend unit tests. If any of those break, the migration has overreached.

## 19. Risks

| # | Risk | Severity | Mitigation |
| --- | --- | --- | --- |
| R1 | Dropping `uq_instruments_symbol` without an equivalent replacement opens a window for duplicate tickers, which would silently split holdings and watchlist entries across two instruments. | **High** | The partial index `uq_instruments_v0_1_symbol` is created in the same transaction as the drop. Explicit negative test. |
| R2 | The migration uses ORM constraint names (`symbol_uppercase`) instead of database names (`ck_instruments_symbol_uppercase`) and fails or silently no-ops. | Medium | Verify names against `information_schema` before authoring; the migration must be run against a clean database and an existing one. |
| R3 | Adding venue to the research `input_digest` invalidates all stored artifacts. | Medium | Explicitly out of scope; the digest payload is not touched. |
| R4 | Scope creep into options/crypto because the schema now "supports" them. | Medium | Application-layer allow-list and `test_instrument_type.py` remain the enforcement point; structural tests must stay at the persistence layer. |
| R5 | Creating a provider-mapping table is read as authorising an Alpaca adapter. | Medium | D3 remains provisional and licensing-blocked; the table is created **empty** and no adapter, credential or configuration surface is added. |
| R6 | Fabricated venue data. Guessing MICs for real instruments would be the identity equivalent of fabricating a price. | Medium | `venue_mic` stays `NULL` unless authored (fixtures) or provider-supplied. No back-fill. |
| R7 | Symbol remains the repository upsert key, so a ticker rename still creates a duplicate instrument and splits user positions. **D18 does not fix this.** | Medium | Documented here as a known open gap; out of scope for this migration. See §20. |
| R8 | `jobs.jobs` payloads may carry symbols rather than UUIDs, outside referential integrity. | Low | Confirm during implementation; no schema change implied. |
| R9 | Renaming the `[symbol]` frontend route would break three source-text test fixtures. | Low | No frontend change is proposed. Flagged for any future change. |

## 20. Unresolved questions that genuinely remain

These are real, and none should be invented by an implementer:

1. **Venue vocabulary authority.** ISO 10383 MIC is the recommendation, but nothing has confirmed the eventual provider exposes MICs rather than display names. If Alpaca returns `NASDAQ`, a translation table is needed and someone must own it. `CHAR(4)` assumes MIC; a looser `TEXT` would hedge at the cost of discipline.
2. **Should `uq_instruments_v0_1_symbol` include `is_active`?** Excluding inactive rows would allow a delisted ticker to be reused by a new listing — which does happen in reality. Including them blocks legitimate reuse. This is a product-data-policy question, not an engineering one.
3. **Ticker renames and corporate actions.** FR-18 already states Atlas does not auto-apply corporate actions. A ticker rename under the current symbol-keyed upsert creates a *second* instrument and splits a user's position. D18 does not resolve this. Whether Atlas needs symbol history, instrument merge, or neither, is undecided — and instrument merge has Evidence-provenance consequences (§9).
4. **Provider vocabulary.** Whether `provider` should be a free-text uppercase string or a constrained set is undecided, and constraining it now would require naming providers, which D3 forbids.
5. **Is `FIXTURE` a provider that should have mapping rows?** Arguably yes for symmetry, arguably no because fixtures are authored to match Atlas symbols and empty rows keep the fallback path honestly exercised. This assessment leans to no.
6. **Non-USD currency.** `ck_instruments_currency_usd` blocks crypto and any non-US listing. Out of v0.1 scope, but it is a second constraint that a future class will hit, and it is worth recording that the identity work does not remove it.
7. **Uppercase check versus crypto notation.** `symbol = upper(symbol)` is fine for tickers; crypto pair notations are not universally uppercase. Not a v0.1 problem.
8. **Whether `venue_mic` should be exposed in the API at all in v0.1.** Adding a field with `NULL` for every row arguably communicates nothing; omitting it means the API changes again later.
9. **Timing.** Should this migration land before Stage 13, or after the Alpaca licensing question resolves? Landing it now keeps Stage 13 free of schema work; landing it later avoids building against unconfirmed vendor symbology. **This is a product-owner sequencing decision, not an engineering one.**
10. **Whether the database should enforce a symbol length limit** to match the application's 32-character rule. Pre-existing gap, natural to fix here, not required by D18.

---

## Confirmation

No implementation, migration, model change, seed change, test change or frontend change was performed by this assessment. The only files written are this document and a changelog line in `docs/engineering/IMPLEMENTATION-PLAN-v0.1.md`. Stage 13 was not started. D3, D4, D7, D9, D14 and D17 are unchanged, the PRD and ADR-001 are unmodified, no additional provider was selected, and options and crypto remain out of v0.1.
