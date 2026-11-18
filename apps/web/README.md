# Atlas Web (`apps/web`)

Next.js App Router + TypeScript client for Atlas (Research Foundation, Stages 3–10).

## Routes

| Route | Purpose |
| --- | --- |
| `/` | Home — framing, auth entry, watchlist/portfolio summaries |
| `/login`, `/register` | Session entry (J1) |
| `/instruments` | Search EQUITY/ETF (J2) |
| `/instruments/[symbol]` | Identity, quote, chart, research lenses, Evidence, notes |
| `/watchlist` | Private watchlist (J3) |
| `/portfolio` | Manually maintained book + server snapshot (J4–J5) |

Shared chrome: `components/AppShell.tsx` (brand, primary nav, account, framing).

## Stage 10

Integration and UX quality for journeys J1–J9:

- Coherent navigation and product framing
- Home workspace summaries (no prediction/signal cards)
- SVG price history chart; research PENDING polling
- Honest missing/unsupported/stale states
- Accessibility basics (labels, focus, alerts)
- Unit tests + backend journey smoke (`test_stage10_journeys`)

See `docs/engineering/STAGE-10-FRONTEND-INTEGRATION.md`.

## Earlier stages (still in tree)

- **Stage 3** — cookie session auth
- **Stage 4** — instruments + fixture market data display
- **Stage 5** — watchlist
- **Stage 6** — portfolio CRUD + server maths display
- **Stage 8** — research lenses + Evidence provenance
- **Stage 9** — private ticker notes

```bash
npm install
npm run dev
```

| Check | Command |
| --- | --- |
| Typecheck | `npm run typecheck` |
| Lint | `npm run lint` |
| Unit tests | `npm run test:unit` |
| Production build | `npm run build` |

## API boundary

All FastAPI communication goes through `lib/api/`:

- `getAtlasApiBaseUrl()` / `atlasFetch()` — shared client (cookies included)
- Auth, instruments, quotes/history, watchlist, portfolio, research, evidence, notes, health

Configure `ATLAS_API_BASE_URL` (server) or `NEXT_PUBLIC_ATLAS_API_BASE_URL` (browser-visible origin only). Never put vendor, LLM, or session secrets in client env vars.

Ensure `WEB_ORIGIN` on the API matches the Next.js origin (default `http://localhost:3000`).

## Hard rules

1. No portfolio maths in the browser.
2. No market-data or LLM API keys in client bundles.
3. Framing (informational research tool / not advice / no certainty) belongs in the
   shell, and must be visible in-page, not footer-only (D14 = A; PRD AC-3).
4. Never invent quotes, profiles, charts, research, or sources.
5. No Predictions, Decisions, Market Context, alerts, or trading UI.
