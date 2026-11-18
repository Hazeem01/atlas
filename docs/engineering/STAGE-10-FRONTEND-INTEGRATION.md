# Stage 10 — Frontend Integration

**Status:** Implemented (2026-08-28)  
**Scope:** Wire Next.js App Router UI to Stages 3–9 APIs for journeys J1–J9.  
**Does not close:** D3, D4, D5–D10, D14, D17, D18 (and related open PRD §7 decisions).

## Objective

Make Atlas feel like one research workstation rather than a set of stage demos.
No new product capabilities beyond v0.1 Research Foundation surfaces.

## Integration architecture

```
apps/web/
  app/                 # App Router pages (Client Components where interactive)
  components/
    AppShell.tsx       # Shared brand, primary nav, account, framing
    PriceHistoryChart.tsx
  lib/
    api/               # Sole FastAPI boundary (credentials: include)
    auth/              # useRequireAuth + 401 redirect helper
    errors/            # Honest J9 error copy from API codes
    framing.ts         # Provisional D14 framing strings
    instruments/       # Display + SVG chart helpers
    portfolio|watchlist|research|notes/
```

- **API is source of truth.** Mutations refetch affected resources.
- **No portfolio maths in the browser** — weights / P&L / concentration are server fields.
- **No vendor/LLM secrets in the client.**
- Fixture market data and fixture research remain labelled as development infrastructure (D3/D7 open).

## Navigation

Authenticated primary nav (via `AppShell`):

| Link | Route |
| --- | --- |
| Home | `/` |
| Instruments | `/instruments` |
| Watchlist | `/watchlist` |
| Portfolio | `/portfolio` |

Instrument detail on-page anchors: Market data · Research · Notes (Evidence provenance opens under Research).

Auth pages (`/login`, `/register`) use AppShell without primary nav.

## J1–J9 coverage

| Journey | Status | Notes |
| --- | --- | --- |
| J1 Enter safely | Done | Register/login, framing, empty home summaries, logout clears session UX |
| J2 Identify instrument | Done | Search, Equity/ETF labels, quote/as-of/cadence, SVG history chart |
| J3 Watch without owning | Done | Add/remove, list, persistence, empty state — no alerts |
| J4 Record the real book | Done | Manual holdings CRUD — not “managed/optimised” |
| J5 Honest portfolio snapshot | Done | Server weights/P&L/concentration; missing price labelled |
| J6 Horizon-tagged research | Done | SHORT/MEDIUM/LONG; EMPTY/PENDING/READY/REJECTED/FAILED |
| J7 Trace a claim | Done | Evidence provenance; READY without evidence is not shown as sourced |
| J8 Thesis note | Done | Private notes CRUD; separate from Research/Evidence |
| J9 Missing data | Done | Typed headlines for NOT_IN_UNIVERSE / UNSUPPORTED / NO_DATA / etc. |

## Frontend states

Every major surface supports:

- **Loading** — session check / data fetch status text
- **Empty** — next-step copy (search, add holding, add note)
- **Error** — API message via `role="alert"`; no stack traces
- **Missing data** — quote/history/price unavailable labels (not £0/$0)
- **Stale** — freshness summary includes stale cadence/as-of
- **PENDING research** — async copy + 2s poll until status changes

## API boundary

All HTTP goes through `lib/api/` (`atlasFetch`, auth, instruments, market history, watchlist, portfolio, research, evidence, notes, health).

Session cookies live on the API origin (`credentials: "include"`). CSRF relies on Origin/`WEB_ORIGIN` alignment (Stage 3).

## Authentication behaviour

1. Public: `/`, `/login`, `/register`
2. Protected pages call `fetchCurrentUser` / `useRequireAuth` and redirect to `/login` when unauthenticated
3. 401 on mutations redirects to `/login`
4. Logout via AppShell clears API session cookie and returns to `/login`
5. Backend ownership remains authoritative — frontend is not a security boundary

## Research / Evidence presentation

- Horizons are organisation lenses, not forecast models
- Generation is explicit and asynchronous (PENDING polling)
- Provenance shows generated-at, model/prompt versions, sources, timestamps
- Fixture corpus only while D7 remains open
- No recommendation/prediction UI

## Notes separation

Private notes are labelled as user-authored. They are never sent to ResearchProvider/LLM (D17). User investment language in notes is displayed as the user’s text only.

## Accessibility / responsive work

- Shared focus-visible outline in `globals.css` and AppShell
- Form labels on auth, search, portfolio, notes
- `role="alert"` / `role="status"` on errors and loading
- Semantic headings; on-page instrument section nav
- Primary nav wraps on narrow viewports; portfolio table remains horizontally scrollable via existing table wrap

## Testing

| Layer | Location |
| --- | --- |
| Unit (display, chart, framing language audit, journeys) | `apps/web/lib/**/*.test.ts` — `npm run test:unit` |
| API journey smoke (User A + User B + negatives) | `backend/tests/integration/test_zz_stage10_journeys.py` |

Playwright browser automation is not required for Stage 10 DoD; the integrated API smoke plus unit language/state contracts cover the acceptance flow. A browser suite can be added in Stage 11/12 if product wants UI regression capture.

## Known limitations

- Pages remain Client Components (forms/charts/polling); RSC data-fetch split deferred
- History chart is SVG closes only (no volume/candles)
- Fixture market data + fixture research only
- No recently-accessed instrument history store (home shows watchlist/portfolio summaries instead)
- Provisional D14 framing copy

## Unresolved product decisions

Left open (do not invent answers):

- **D3** market-data vendor / delayed vs EOD vs RT
- **D4** universe cutoff
- **D7** AI corpus / production LLM
- **D9** auth IdP long-term
- **D14** legal framing final copy
- **D17** holdings/notes → third-party LLM consent
- **D5/D6/D8/D10/D18** and related PRD §7 items

## Out of scope (confirmed absent)

No Market Context, Prediction, Decision, alerts, ML, optimisation, paper trading, broker, options, crypto, live quotes, billing, multi-portfolio, tax lots, or placeholder cards for those features.
