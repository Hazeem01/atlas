# Stage 5 — Watchlist

**Status:** Implemented (2026-08-27). Engineering note — does not close product decisions.  
**Related:** Tech Spec §11 / §14.2 `/watchlist`, Implementation Plan Stage 5, PRD FR-12 / AC-11 / AC-25.

## What was built

Authenticated per-user watchlist on top of Stage 2 `watchlist.watchlist_items`, Stage 3 sessions, and Stage 4 instruments + market-data.

Flow:

```
HTTP → AuthenticatedPrincipal → WatchlistService
        → InstrumentService (EQUITY/ETF eligibility)
        → WatchlistRepository → PostgreSQL
        → MarketDataService (quote enrichment at read time)
```

## API (Tech Spec §14.2)

| Method | Route | Auth | Purpose |
| --- | --- | --- | --- |
| GET | `/api/v1/watchlist` | Yes | List owned items + quote summary |
| POST | `/api/v1/watchlist/items` | Yes | Add by `instrument_id` **or** `symbol` |
| DELETE | `/api/v1/watchlist/items/{id_or_symbol}` | Yes | Remove owned item |

Identity always comes from the session cookie. Client-supplied `user_id` is ignored.

Errors include: `401 UNAUTHENTICATED`, `404 NOT_IN_UNIVERSE`, `404 UNSUPPORTED_INSTRUMENT`, `409 ALREADY_ON_WATCHLIST`, `404 WATCHLIST_ITEM_NOT_FOUND`, `400 VALIDATION`.

## Database

Reuses Stage 2 table `watchlist.watchlist_items` (unique `(user_id, instrument_id)`, user CASCADE, instrument RESTRICT). **No new migration.**

## Frontend

Minimal Next.js surfaces:

- `/watchlist` — list, empty state, remove, quote/as-of/missing/stale
- Instrument detail — Add to watchlist / Remove from watchlist
- Home — link to watchlist

No alerts, recommendations, buy/sell/hold, or portfolio UI.

## Temporary assumptions (not product decisions)

| Assumption | Notes |
| --- | --- |
| One logical watchlist per user | Tech Spec §11; table keyed by `user_id` |
| DELETE path accepts id or symbol | Tech Spec path uses `{instrument_id}`; symbol accepted for UX parity with instruments |
| Fixture quotes on list read | Same Stage 4 `MarketDataService` path; **D3 open** |
| Minimal watchlist UI in Stage 5 | Implementation plan DoD was API-only; Stage request included frontend |

## Open product decisions (untouched)

| ID | Status |
| --- | --- |
| **D3** | Open — production market-data vendor |
| **D4** | Open — instrument universe cutoff |
| **D5–D10, D14, D17, D18** | Open — unchanged by Stage 5 |

Alerts remain out of scope. Portfolio remains Stage 6.
