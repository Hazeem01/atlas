# Stage 4 — Market-data port, fixture provider, and open decisions

**Status:** Implemented (2026-08-27). Engineering note — does not close product decisions.  
**Related:** Tech Spec §15, Implementation Plan Stage 4, PRD D3 / D4 / D18.

## Market-data port

Domain and application code depend only on:

- `atlas.modules.market_data.ports.MarketDataProvider`
- `atlas.modules.market_data.ports.MarketDataStore`

Normalised types live in `atlas.modules.market_data.domain.models` (`ProviderQuote`, `ProviderBar`, `Quote`, `PriceHistory`, …). Vendor SDK response objects must not cross this boundary.

Port capabilities:

| Method | Purpose |
| --- | --- |
| `search_symbols` | Optional vendor universe hints |
| `get_quote` | Delayed/EOD quote or `None` (missing) |
| `get_price_history` | Session bars for a labelled range or `None` |
| `health` | Readiness without credentials |

## Fixture provider (not production)

`FixtureMarketDataProvider` (`infrastructure/market_data/fake_provider.py`) is the Stage 4 deferred fallback while **D3 remains open**.

- Source id: `fixture-dev`
- Cadence: `DELAYED` or `EOD` only — never labelled live/real-time
- Deterministic prices and weekday history for known symbols
- Explicit missing quote (`ZZNQ`), missing history (`ZZNH`), stale quote (`ZZST`)
- Fail-closed mode for provider-unavailable tests

**This is development/test data only.** It must not be presented as production market data.

Seed the fixture instrument universe:

```bash
make seed-instruments
# or: cd backend && python -m atlas.scripts.seed_instruments
```

## Provider replacement strategy

1. Implement `MarketDataProvider` for the chosen vendor after D3 closes.
2. Map vendor payloads → `ProviderQuote` / `ProviderBar` inside the adapter.
3. Wire selection in `api/deps.get_market_data_provider` via `MARKET_DATA_PROVIDER`.
4. Do **not** change portfolio, research, Evidence, instrument identity, or calculation modules for a vendor swap.

Raw vendor payloads may later be preserved in object storage (engineering rule 7); Stage 4 persists normalised rows in `market_data.market_quotes` and `market_data.market_price_history` with `source` + temporal metadata.

## Temporary assumptions (not product decisions)

| Assumption | Notes |
| --- | --- |
| Unique uppercase ticker identity | Stage 2 DB convention; **D18 open** |
| Fixture universe of a few symbols | Engineering seed; **D4 open** |
| `MARKET_DATA_PROVIDER=fake` | Engineering default; **D3 open** |
| Stale threshold = 7 days | Engineering label for fixture/tests, not an SLA |
| Delayed ≈ 15 minutes behind clock for fixture | Illustrative only |

## Open product decisions

| ID | Status |
| --- | --- |
| **D3** | Open — production market-data vendor and delayed vs EOD vs real-time |
| **D4** | Open — instrument universe cutoff |
| **D18** | Open — canonical identifier strategy for later options/crypto |

Stage 4 does not close these. Extensibility for future `OPTION` / `CRYPTO` types remains at the DB/application allow-list boundary (POD-6).
