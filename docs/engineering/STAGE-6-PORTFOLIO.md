# Stage 6 — Portfolio Foundation

**Status:** Implemented (2026-08-27). Engineering note — does not close product decisions.  
**Related:** Tech Spec §8 / §14.2 `/portfolio` / §18, Implementation Plan Stages 6–7, PRD FR-13–FR-19 / AC-12–AC-18 / AC-25.

## Scope

v0.1 manually maintained, long-only, USD portfolio foundation:

- Exactly one portfolio per user (`UNIQUE(portfolios.user_id)`)
- Holdings CRUD (add / edit / delete)
- Positive quantity only
- Optional average cost (USD, user-entered)
- Optional acquired-on date
- Market-value enrichment via `MarketDataService`
- Deterministic weights, unrealised P&L vs average cost, thin concentration
- Honest missing-price handling

**Out of scope:** cash ledger, tax lots, orders/fills, brokers, shorts, leverage, optimiser, predictions, Decisions, recommendations, alerts.

## Architecture

```
HTTP → AuthenticatedPrincipal → PortfolioService
        → InstrumentService (EQUITY/ETF eligibility)
        → PortfolioRepository → PostgreSQL (Stage 2 tables)
        → MarketDataService → MarketDataProvider (fixture-dev)
        → atlas.calculation (pure maths)
```

Business logic does **not** live in FastAPI handlers, `main.py`, frontend components, or LLM prompts.

## API routes (Tech Spec §14.2)

| Method | Route | Auth | Purpose |
| --- | --- | --- | --- |
| GET | `/api/v1/portfolio` | Yes | Book + snapshot (get-or-create) |
| POST | `/api/v1/portfolio/holdings` | Yes | Add holding |
| PATCH | `/api/v1/portfolio/holdings/{holding_id}` | Yes | Edit quantity / cost / date |
| DELETE | `/api/v1/portfolio/holdings/{holding_id}` | Yes | Remove holding |

Identity always comes from the session cookie. Client-supplied `user_id` is ignored.

Instrument identity is immutable on PATCH (quantity, `average_cost`, `acquired_on` only).

### Errors

| Code | HTTP | Meaning |
| --- | --- | --- |
| `UNAUTHENTICATED` | 401 | No valid session |
| `NOT_IN_UNIVERSE` | 404 | Unknown instrument |
| `UNSUPPORTED_INSTRUMENT` | 404 | Non EQUITY/ETF |
| `DUPLICATE_HOLDING` | 409 | Instrument already held |
| `HOLDING_NOT_FOUND` | 404 | Missing or not owned |
| `INVALID_QUANTITY` | 400 | Quantity ≤ 0 |
| `INVALID_AVERAGE_COST` | 400 | Average cost ≤ 0 when supplied |
| `VALIDATION` | 400 | Request shape invalid |

Cross-user access returns `HOLDING_NOT_FOUND` (404) — no existence leak.

## Calculation formulas (Tech Spec §18)

```text
market_value = quantity × price

total_priced_market_value = Σ market_value for holdings with valid prices

weight = market_value / total_priced_market_value
         (null if total_priced_market_value = 0)

unrealised_pnl = (price - average_cost) × quantity
                 (only when average_cost and price are present)

largest_weight = max(weights) over priced holdings
holding_count = count(all holdings)
priced_holding_count = count(priced holdings)
```

Missing prices: holding remains visible; `pricing_status = MISSING_PRICE`; excluded from weight denominator; never zero-filled.

P&L is labelled as unrealised P&L versus **user-entered average cost** — not audited performance, TWR, MWR/IRR, or benchmark return.

Concentration is exposed as largest holding weight (+ holding counts). It is **not** a risk model, VaR, or factor exposure.

## Ownership model

For every operation:

1. Authenticate session → principal
2. Derive `user_id` from principal only
3. Get-or-create the user’s single portfolio
4. Verify holding belongs to that portfolio (join on `portfolio.user_id`)
5. Perform the operation

A second portfolio cannot be created through the API (DB unique + get-or-create).

## Missing-data / provider behaviour

- Quote available (including STALE): `PRICED`; included in weights
- Quote missing (`ZZNQ`-style): `MISSING_PRICE` / `MISSING_PRICE`
- Provider fail-closed: holdings still load; prices marked `MISSING_PRICE` / `PROVIDER_UNAVAILABLE`; book is not corrupted

Never fabricate a price. Never convert missing data to zero market value or silent zero weight.

## Database

Reuses Stage 2 tables:

- `portfolio.portfolios`
- `portfolio.holdings`

**No new migration.** Schema already supports quantity, optional average cost, optional acquired-on, uniqueness constraints, and USD base currency.

## Frontend

Route: `/portfolio`

Shows empty state, holdings table, summary (total priced MV, largest weight, holding counts), add/edit/delete forms. Framing: **manually maintained portfolio**. No buy/sell, optimiser, recommendation, or prediction UI.

## Testing

- Unit: quantity/cost rules, calculation kernel, application service (ownership, enrichment, provider failure)
- Integration/API: CRUD, one portfolio, duplicates, unsupported instruments, missing quotes, cross-user isolation, auth
- Frontend: formatting helpers (weight, P&L, missing price, empty/concentration copy)

## Temporary assumptions (not product decisions)

| Assumption | Notes |
| --- | --- |
| Fixture market data | D3 open |
| No cash row | D5 open |
| Optional average cost (not tax lots) | D6 open |
| Current auth implementation | D9 open |
| Ticker identity | D18 open |
| Stage 7 calculation kernel delivered with Stage 6 | Implementation Plan split Stages 6/7; Stage request required snapshot maths now |

## Open product decisions (untouched)

D3, D4, D5, D6, D7, D8, D9, D10, D14, D17, D18 remain open.

## Deviations

1. **Implementation Plan Stage 6 vs 7:** The Stage 6 request explicitly required market value, weights, P&L, and concentration. Those calculation-kernel items (plan Stage 7) are included here so `GET /portfolio` returns a full snapshot per Tech Spec §14.2 / §18.
2. **PATCH body:** Spec’s add/patch request mentions `instrument_id|symbol`; edit keeps instrument immutable (preferred by Stage request and safer for UNIQUE(portfolio, instrument)).
3. **DELETE returns refreshed portfolio** (200 + body) rather than 204, so the UI can refresh snapshot maths in one round-trip.
