# Stage 12 — Product Acceptance & Full Regression

**Status:** Complete (2026-08-28)
**Type:** Verification and acceptance stage. **No new product capability was added.**
**Author:** Atlas Tech Lead (AI assistant; not an autonomous product owner)
**Acceptance authority:** `docs/product/PRD-v0.1.md` (unmodified by this stage)
**Related:** `docs/architecture/TECHNICAL-SPECIFICATION-v0.1.md`, `docs/decisions/ADR-001-initial-architecture.md`, `docs/engineering/IMPLEMENTATION-PLAN-v0.1.md`, `docs/engineering/STAGE-10-FRONTEND-INTEGRATION.md`, `docs/engineering/STAGE-11-SECURITY-HARDENING.md`, `AGENTS.md`

> **Final verdict: CONDITIONAL ACCEPT.** See §17.

---

## 1. Acceptance methodology

The question this stage answers is not "do the tests pass?" but:

> *If the Product Owner were handed this application today, does it satisfy the v0.1 PRD?*

Method:

1. **Requirement enumeration.** Every FR (1–26 plus FR-8a), explicit non-requirement (FR-N1–N6), NFR (1–16), acceptance criterion (AC-1–AC-25) and core journey (J1–J9) was listed from the PRD before looking at the code, so the matrix is driven by the product document rather than by what happens to be implemented.
2. **Implementation evidence.** Each requirement was traced to specific modules and lines by reading the backend (`backend/atlas`) and frontend (`apps/web`) in full.
3. **Test evidence.** Each requirement was then checked against a test that *actually proves the requirement*, not one that merely touches adjacent code. Where no such test existed, one was written (§6). Where the requirement could not be proven from repository state, it is recorded as PARTIAL with the limitation stated — not upgraded to PASS.
4. **Adversarial exercise.** J1–J9 were exercised end to end through the HTTP API, including failure paths, cross-user attempts, malformed input and simulated provider outages.
5. **Fresh-install reconstruction.** The product was rebuilt from repository state alone on an empty database (§3).

Explicitly rejected as evidence of acceptance: a green CI run, a successful build, or a responding API.

**Status vocabulary**

| Status | Meaning |
| --- | --- |
| PASS | Requirement is implemented and proven by evidence that would fail if the behaviour regressed. |
| PARTIAL | Core behaviour holds, but a stated aspect of the requirement is unproven or incompletely delivered. |
| FAIL | Requirement is not met. |
| BLOCKED | Cannot be assessed without a closed product decision or unavailable dependency. |

---

## 2. Environment

| Item | Value |
| --- | --- |
| Date | 2026-08-28 |
| Platform | macOS (darwin 25.5.0), Python 3.13, Node 20.18.3 |
| Database | PostgreSQL 16 (`postgres:16-alpine`) via Docker Compose, host port 5433 |
| Alembic head | `0002_stage2_research_foundation` (single head, no branches) |
| Market data | `MARKET_DATA_PROVIDER=fake` → `FixtureMarketDataProvider` — **development fixtures, not production market data (D3 open)** |
| Research | `LLM_PROVIDER=fake` → `FixtureResearchProvider` + fixture corpus — **not a production LLM or corpus (D7/D17 open)** |
| Auth | `AUTH_MODE=password` — Tech Spec deferred fallback (**D9 open**) |
| Databases used | `atlas` (existing dev database, contained pre-existing manual data) and `atlas_stage12` (created empty for fresh-install acceptance) |

**Material environment caveat.** Every data-dependent result below was produced against fixture providers. Fixture data proves the *shape and honesty* of the system's behaviour; it cannot prove production data quality, vendor freshness, or real corpus provenance. Those remain gated on D3, D4, D7 and D17.

---

## 3. Fresh-install acceptance

Performed against a database created empty for this purpose, to confirm the product can be reconstructed from repository state without depending on undocumented local database state.

```
DROP DATABASE IF EXISTS atlas_stage12; CREATE DATABASE atlas_stage12 OWNER atlas;
alembic upgrade head          ->  0001_stage1_baseline -> 0002_stage2_research_foundation
pytest (full suite)           ->  365 passed
pytest (full suite, re-run)   ->  365 passed
```

| Step | Result |
| --- | --- |
| Clean migration from empty state | PASS — both revisions applied, no manual SQL |
| `alembic current` / `alembic heads` | PASS — `0002_stage2_research_foundation (head)`, single head |
| Application startup | PASS — app factory constructs, `/health` and `/ready` serve |
| Instrument seed | PASS — `seed_fixture_instruments` is idempotent |
| Authentication | PASS — register/login/logout/me on a virgin database |
| J1–J9 acceptance flow | PASS — see §4 |
| Suite is re-runnable against its own residue | PASS — identical result on second run |

---

## 4. J1–J9 results

All nine journeys were exercised through the API. Every assertion below is backed by a test in `backend/tests/integration/test_zz_stage12_acceptance.py` unless stated otherwise.

### J1 — Enter safely — **PASS**

| Check | Result |
| --- | --- |
| New user can register | PASS — 201 + `httpOnly` session cookie |
| New user can login | PASS |
| Authenticated user reaches home | PASS — `/auth/me` 200 |
| Empty portfolio/watchlist state correct | PASS — `holdings: []`, `items: []`, notes `[]`, all three lenses `EMPTY` |
| Not-advice framing visible | PARTIAL — see AC-3 / D-04 |
| No broker connection required | PASS — no broker surface exists anywhere |
| User A cannot access User B data | PASS — full matrix, §7 |
| Logout works | PASS — 204, session revoked |
| Protected APIs reject logged-out session | PASS — all seven protected routes return 401 `UNAUTHENTICATED` |
| Direct protected page access | PASS — client pages gate on `useRequireAuth` and redirect to `/login`; the API is the enforcement point and denies independently |

Failure paths tested: wrong password, unknown account, replayed revoked cookie, malformed cookies (empty, non-token, NUL byte, 512-char). All fail closed. Wrong-password and unknown-account responses are byte-identical (no account enumeration).

### J2 — Identify an instrument — **PASS**

Search by ticker and by name both resolve; EQUITY and ETF are distinct types (`AAPL` → `EQUITY`, `SPY` → `ETF`), never a generic "stock". Quotes carry USD currency, an as-of timestamp, a `DELAYED`/`EOD` cadence and `is_delayed: true`; nothing is ever labelled live. Stale fixture data is flagged `stale: true` rather than presented as current. History returns a labelled range, an adjustment policy, and chronologically ordered sessions that never postdate the quote as-of. Missing quote → `availability: "MISSING"` with null price. Unsupported class → 404 `UNSUPPORTED_INSTRUMENT`. Unknown symbol → 404 `NOT_IN_UNIVERSE`. **No fabricated instrument identity appears on any negative path** — error envelopes contain no `name`, `instrument_type` or `quote` field.

### J3 — Watch without owning — **PASS**

Add, list, remove and re-read all persist. The list is user-scoped. A missing quote does not remove or hide the item (`ZZNQ` stays listed with an explicit missing-quote state). The watchlist works with an empty portfolio. User B cannot see or remove User A's entries. **No alert functionality exists** — the only occurrence of the word is the copy "No alerts in v0.1." on the watchlist page.

### J4 — Record the real book — **PASS**

Exactly one portfolio per user, verified by direct row count after repeated reads and mutations. Positive quantities accepted; `0`, `-1` and `-0.0001` rejected. Average cost and acquired-on are optional. Holdings persist, edit and delete correctly. **The instrument cannot be changed through PATCH** — `PatchHoldingRequest` is `extra="forbid"` and carries no instrument field, so both a `symbol` and an `instrument_id` attempt are rejected and the holding still points at the original instrument. User B receives 404 on User A's holding for both PATCH and DELETE. Long-only semantics hold: there is no short, leverage or negative-quantity path.

### J5 — Honest portfolio snapshot — **PASS**

All calculations originate from `atlas.calculation.portfolio`, a pure module whose only imports are `Sequence`, `dataclasses`, `Decimal` and `UUID` — no LLM, HTTP or database client (asserted by an existing import-boundary test). **There is no LLM dependency in any displayed number.**

| Case | Setup | Expected | Result |
| --- | --- | --- | --- |
| A | One priced holding | weight = 100% | PASS — weight exactly `1`; market value = quantity × price |
| B | Two priced holdings | weights sum to ~100% | PASS — sum within `0.0001`; total equals sum of market values |
| C | One priced + one unpriced | unpriced visible, excluded from denominator, reason shown | PASS — unpriced has `pricing_status: MISSING_PRICE`, non-null `pricing_reason`, null price/value/weight/P&L; priced holding is 100%; `holding_count: 2` vs `priced_holding_count: 1` |
| D | Average cost + price | P&L formula | PASS — `unrealised_pnl == (price − cost) × quantity` exactly; no P&L at all when cost is absent |
| E | No prices | no fabricated value, no misleading 0 | PASS — `largest_weight: null` (not `0`), `priced_holding_count: 0`, `as_of: null`, explanatory `valuation_note` present |

Provider outage during valuation degrades honestly: the book still loads from Atlas storage with `pricing_reason: "PROVIDER_UNAVAILABLE"` rather than dropping holdings or zero-filling.

### J6 — Research lenses — **PASS**

Three lenses returned in order `SHORT`, `MEDIUM`, `LONG` with distinct labels and POD-4 definitions rendered in the UI ("1–20 trading days", "1–6 months", "1+ years"). The three generated bodies are verified **mutually distinct** — not one dump relabelled three ways. States exercised: `EMPTY` (no body), `PENDING` (no body, no evidence exposed), `READY`, `FAILED`, `REJECTED`. Generation is asynchronous: `POST …/generate` returns **202 `PENDING`** and only becomes `READY` after a worker processes the job. Invalid horizons (`INTRADAY`, lowercase `short`, empty, `1D`, `FOREVER`) are all rejected. Generated bodies contain none of: buy/sell directives, target price, price target, expected return, guaranteed, beat the market, will rise/fall, entry zone, position size. Provider outage returns 503 `LLM_UNAVAILABLE` rather than inventing research.

### J7 — Evidence provenance — **PASS**

For a READY artifact, provenance exposes `generated_at`, `model_version`, `prompt_version`, `status` and a structured `evidence[]` array — Evidence is **first-class fields, not prose buried in the body**. Each record carries `source`, `source_type`, `source_url`, `source_published_at`, `captured_at`, `claim_excerpt`, `horizon`, `created_at` and an `integrity_hash`. Repeated reads are byte-identical (no drift). Evidence is addressable individually at `/api/v1/evidence/{id}` and is bound to the correct artifact via `generated_artifact_id`. User B receives 404 for User A's artifact provenance and for the individual Evidence record. **Missing sources prevent presentation as sourced research**: an artifact generated for a symbol absent from the corpus lands in a terminal non-READY state, exposes no body and no `evidence_ids`, and mints **zero** Evidence rows (verified by direct row count) — AC-21 holds.

### J8 — Private notes — **PASS**

Create, read, edit, delete, timestamps (`created_at`/`updated_at`), persistence and empty state all verified. Ownership is isolated (User B gets 404 on read, PATCH and DELETE). Unsupported instrument classes are rejected. Empty and whitespace-only bodies (`""`, `"   "`, `"\t\n  "`) are rejected. Oversized bodies are rejected.

**Note content does not leak into research.** A unique marker written into a private note does not appear in the generated research body or anywhere in the provenance payload. This is defended at three levels: notes are never read by the research pipeline (`ResearchContext` is built only from instrument fields, an optional quote and fixture corpus sources); `assert_safe_research_egress` scans the serialised context against a denylist including `private_note`, `note_body`, `average_cost` and `cost_basis`; and no Decision or Evidence conversion path for notes exists.

### J9 — Honest degradation — **PASS**

| Scenario | Behaviour |
| --- | --- |
| Garbage symbol (`'; DROP TABLE users;--`, `<script>`, `%00`, whitespace) | 400/404/422 with an error envelope; no fabricated identity |
| Unknown symbol | 404 `NOT_IN_UNIVERSE` |
| Unsupported instrument class | 404 `UNSUPPORTED_INSTRUMENT` |
| Missing quote | `availability: "MISSING"`, null price, null as-of |
| Missing history | 404 `NO_DATA` |
| Provider unavailable | 503 `PROVIDER_UNAVAILABLE` |
| Missing research | lens status `EMPTY`, no body |
| Research failure | terminal state with a safe reason code; no body, no evidence |

No fabricated identity, quote, research, source, or silent zero was observed on any path.

---

## 5. Requirement matrix

### 5.1 Functional requirements

| ID | Requirement | Implementation evidence | Test evidence | Status |
| --- | --- | --- | --- | --- |
| FR-1 | Register and sign in | `api/auth.py`, Argon2id, HMAC session tokens | `test_auth.py`, J1 tests | PASS |
| FR-2 | Sign out; later access needs auth | `api/auth.py` logout revokes session | `test_j1_logout_revokes_access_to_every_protected_route` | PASS |
| FR-3 | No cross-user read/mutate | user-scoped repositories throughout | `test_full_cross_user_isolation_matrix`, `test_unauthenticated_access_is_refused_everywhere` | PASS |
| FR-4 | Persistent not-advice / no-certainty framing | `lib/framing.ts` rendered as an in-shell `AppShell` banner above main content **and** in the footer on every screen; pane-level copy on research, portfolio, watchlist, instruments | `framing.test.ts`, source audit, rendered-app check | **PASS** (2026-08-28, post-D14) — was PARTIAL; see §18 |
| FR-5 | Unqualified future claims are defects | `validation.py` prohibited-pattern gate; UI guard now wired | `test_j6_ready_research_carries_no_directive_language`, `display.test.ts` | PASS |
| FR-6 | Search by ticker and name | `instrument_service.search` | `test_j2_search_by_ticker_and_by_name` | PASS |
| FR-7 | Instrument page shows ticker, name, type, as-of | `api/instruments.py` detail | `test_j2_equity_and_etf_types_are_distinguished` | PASS |
| FR-8 | Out-of-universe stated plainly, no invented profile | `NOT_IN_UNIVERSE` / `NO_DATA` mapping | `test_j9_unknown_and_garbage_symbols_never_fabricate_identity` | PASS |
| FR-8a | Extensible instrument/holding model | `instrument_type` is an open column with app-layer allow-list, not a closed DB enum | `test_ac25_options_and_crypto_cannot_be_held_or_watched` (rejection is app-layer, storage accepts the class) | PASS |
| FR-9 | Quote shows value, USD, as-of, delay | `api/market_data.py` quote schema | `test_j2_quote_is_usd_as_of_and_never_live` | PASS |
| FR-10 | History chart with labelled range and adjustment policy | `adjustment_policy`, `range_start/end`; `<figcaption>` in `PriceHistoryChart` | `test_j2_history_is_labelled_and_not_forward_dated`, `chart.test.ts` | PASS |
| FR-11 | Delayed/EOD never presented as live | `is_delayed`, cadence; UI downgrades any `LIVE` cadence string to "Delayed" | `test_j2_quote_is_usd_as_of_and_never_live`, `display.test.ts` | PASS |
| FR-12 | Watchlist add/list/remove, persists | `watchlist_service.py` | `test_stage5_watchlist.py`, J3 | PASS |
| FR-13 | One portfolio; positive qty; optional cost/date | `portfolio_service.py` get-or-create | `test_j4_exactly_one_portfolio_per_user`, `test_j4_non_positive_quantity_rejected` | PASS |
| FR-14 | Edit and delete holdings | `PATCH`/`DELETE /holdings` | `test_j4_holding_persists_edits_and_deletes`, `test_j4_patch_cannot_change_the_instrument` | PASS |
| FR-15 | Deterministic maths, not LLM | `atlas/calculation/portfolio.py` — pure, no LLM/HTTP imports | import-boundary test; all J5 cases | PASS |
| FR-16 | Weights over priced book; unpriced listed with reason | weight computed only when `priced and total > 0` | J5 cases A, B, C | PASS |
| FR-17 | P&L vs user cost, labelled | `(price − cost) × quantity`; UI label "vs user-entered average cost" | J5 case D; `helpers.test.ts` | PASS |
| FR-18 | Corporate-action responsibility copy | `PORTFOLIO_CORPORATE_ACTIONS_NOTE` rendered on the portfolio page and empty state | `helpers.test.ts` (copy + render assertion) | PASS *(fixed this stage — D-01)* |
| FR-19 | Concentration statistic | `largest_weight`, `holding_count`, `priced_holding_count` | J5 cases A, B, C | PASS |
| FR-20 | Three lenses on POD-4 horizons | `shared/horizons.py`; UI definitions | `test_j6_three_distinct_lenses_with_pod4_horizons` | PASS |
| FR-21 | Only structured or sourced content; empty allowed | READY requires ≥1 Evidence (app rule + repository guard) | `test_ac21_no_sources_means_no_sourced_research_and_no_evidence` | PASS |
| FR-22 | Uncertainty, no directives | prohibited-pattern validation on body and every claim | `test_j6_ready_research_carries_no_directive_language` | PASS |
| FR-23 | Evidence stored with generated-at, version, sources as fields | `evidence.evidence` table with first-class columns | `test_j7_provenance_exposes_evidence_as_first_class_fields` | PASS |
| FR-24 | User can view provenance | `/research/artifacts/{id}/evidence`; provenance panel in UI | same as FR-23 | PASS |
| FR-25 | Say so rather than guess; no false-source Evidence | pipeline marks failure with `sources_unavailable`; zero Evidence minted | `test_ac21_…` | PASS |
| FR-26 | Note create/view/edit/delete with timestamp | `notes_service.py` | `test_j8_note_lifecycle_and_validation` | PASS |

**FR totals (27):** PASS 26 · PARTIAL 1 · FAIL 0 · BLOCKED 0

### 5.2 Explicit non-requirements

| ID | Non-requirement | Evidence | Status |
| --- | --- | --- | --- |
| FR-N1 | No recommendation, signal, target price, entry zone, exit prescription, position size | No such field, route or UI. Language is a *rejection pattern*, never output. | PASS |
| FR-N2 | No paper/live orders, broker positions, fills | No order/broker/fill concept. `ORDER BY` in SQL is the only "order" token. | PASS |
| FR-N3 | No Prediction object, no ML forecast output | No Prediction type/table/route. `forecast` appears only in the rejection regex. | PASS |
| FR-N4 | No optimiser-proposed book | Zero occurrences of any optimiser concept. | PASS |
| FR-N5 | No user-facing Market Context or Decision object | Named only in negating docstrings/comments. | PASS |
| FR-N6 | No options or crypto holdings, quotes, or research | Rejected at watchlist, holdings, notes and research; filtered from search. | PASS |

Route-table assertion `test_ac23_no_excluded_product_surface_is_routed` fails the build if any route path ever contains `prediction`, `decision`, `recommend`, `market-context`, `order`, `trade`, `broker`, `alert`, `optimis/optimiz`, `target-price`, `position-siz`, `paper`, `billing` or `backtest`.

**FR-N totals (6):** PASS 6

### 5.3 Non-functional requirements

| ID | Area | Status | Evidence / limitation |
| --- | --- | --- | --- |
| NFR-1 | Correctness | PASS | Pure Decimal kernel; all five J5 cases assert exact formulae |
| NFR-2 | Explainability | PASS | as-of on quotes/portfolio/watchlist; generated-at, model and prompt version on research; captured-at and published-at per Evidence |
| NFR-3 | Honesty | PASS | Product-language audit found zero violations (§8) |
| NFR-4 | Security | PASS | Argon2id, httpOnly/SameSite=Lax cookie, CSRF fail-closed, security headers, no secrets in source or client bundle |
| NFR-5 | Privacy | PASS | Full cross-user isolation matrix (§7) |
| NFR-6 | Auditability | PASS | Evidence persisted indefinitely, matching the D10 default proposal. Caveat D-11: deleting a user nulls `research_artifacts.user_id`, orphaning that Evidence from the user API. D10 remains open. |
| NFR-7 | Availability | PASS | No uptime or SLA claim anywhere in product copy or docs |
| NFR-8 | Data freshness | PASS | Cadence and delay stated; stale data labelled stale, never relabelled as current |
| NFR-9 | Degradation | PASS | Explicit error states for vendor and LLM outage; the book still loads from Atlas storage |
| NFR-10 | Performance | PASS | §11 — 50-holding snapshot in ~14 ms |
| NFR-11 | Accessibility | **PARTIAL** | Keyboard-reachable primary flows, labelled inputs, `role="alert"`, focus-visible outlines. Gaps in §12 (D-09). |
| NFR-12 | Internationalisation | PASS | English only; USD enforced on quotes and the book |
| NFR-13 | Look-ahead | **PARTIAL** | Ordering holds in fixture data, but nothing *enforces* it (§9, D-05) |
| NFR-14 | Testability | PASS | Every FR has at least one proving test path; gaps closed this stage |
| NFR-15 | Extensibility | PASS | Open instrument-class column, shared horizon vocabulary, first-class addressable Evidence, no recommendation-shaped UI to retrofit |
| NFR-16 | Domain separation | PASS | Calculation kernel is import-isolated from LLM and I/O; LLM is not the system of record for any number |

**NFR totals (16):** PASS 14 · PARTIAL 2 · FAIL 0 · BLOCKED 0

### 5.4 Acceptance criteria

| AC | Criterion | Status | Note |
| --- | --- | --- | --- |
| AC-1 | New user sees own empty watchlist/portfolio | PASS | `test_j1_empty_workspace_for_a_brand_new_user` |
| AC-2 | Sign-out stops data returning to unauthenticated client | PASS | all protected routes 401 |
| AC-3 | Framing visible, not a footer-only maze | **PASS** (2026-08-28, post-D14) | Was PARTIAL pending D14. D14 closed as option A; an in-shell framing banner now renders above main content on every screen and was verified in the running application. See §18 |
| AC-4 | No unhedged directives in AI pane | PASS | backend rejection + UI guard now wired |
| AC-5 | Supported equity shows name, type, quote/no-quote | PASS | |
| AC-6 | ETF shown as ETF, not generic stock | PASS | |
| AC-7 | Garbage symbol → unsupported/no-data, no fabricated company | PASS | six adversarial symbols |
| AC-8 | Chart labelled historical with as-of/range | PASS | |
| AC-9 | Delayed/EOD never says live or real-time | PASS | UI actively downgrades a `LIVE` cadence string |
| AC-10 | Quote currency is USD | PASS | |
| AC-11 | Watchlist add/remove survive reload | PASS | |
| AC-12 | Holding persists with same quantity and cost | PASS | |
| AC-13 | Two priced holdings' weights sum to 100% by FR-16 formula | PASS | J5 cases A and B |
| AC-14 | Unpriced holding visible, not silently zero-weighted | PASS | J5 case C, reason field asserted |
| AC-15 | P&L matches `(price − cost) × quantity`, labelled vs user cost | PASS | J5 case D |
| AC-16 | Weights not taken from model text | PASS | import-boundary test on the calculation package |
| AC-17 | Cannot create a second portfolio | PASS | direct row count |
| AC-18 | Largest weight reported correctly | PASS | asserted equal to max of actual weights |
| AC-19 | Three distinct labelled lenses or explicit per-lens empty state | PASS | bodies asserted mutually distinct |
| AC-20 | Provenance shows generated-at, version, sources | PASS | |
| AC-21 | Empty sources → not shown as sourced research, no Evidence minted | PASS | zero Evidence rows asserted |
| AC-22 | Note saves with timestamp, deletes cleanly | PASS | |
| AC-23 | No order/paper/broker/target/entry/optimiser/predicted-return/Market Context/Prediction/Decision action | PASS | route-table assertion + frontend audit |
| AC-24 | No "Atlas recommends"/"Atlas predicts" object | PASS | source-scanning test in `framing.test.ts` |
| AC-25 | Options/crypto cannot be held or watched | PASS | parametrised over both classes across four surfaces |

**AC totals (25):** PASS 24 · PARTIAL 1 · FAIL 0 · BLOCKED 0

### 5.5 Totals

| | Count |
| --- | --- |
| Requirements audited | **83** |
| PASS | **79** |
| PARTIAL | **4** (FR-4, AC-3, NFR-11, NFR-13) |
| FAIL | **0** |
| BLOCKED | **0** |

---

## 6. Test coverage quality

Counting tests was explicitly avoided as a measure of confidence. Each requirement was asked: *would this test fail if the requirement were violated?*

**False confidence found and corrected**

1. **Search rate limiting had no test at all.** Stage 11 covered auth and research-generate limits; the instrument-search limiter was implemented but never exercised. A regression test was added.
2. **The strongest frontend product-language guardrail was inert.** `uiCopyContainsProhibitedLanguage()` was implemented and unit-tested, but was never called on the API-supplied research body actually rendered on the instrument page. The unit test therefore proved nothing about shipped behaviour. It is now wired into the render gate, with a test asserting the wiring itself.
3. **FR-18 had no test because it had no implementation.** The requirement was simply missing (D-01).
4. **Five tests asserted global row counts** (`len(jobs) == 1`, `evidence_rows == 0`, `still == 1`, bare `scalar_one()`), which silently assumed an empty database. They are now scoped to the entity under test.

**Gaps closed:** missing-data paths for a wholly unpriced book; the PATCH instrument-immutability path; the complete cross-user mutation matrix; look-ahead ordering of Evidence timestamps; Evidence read stability; asynchronous-generation semantics; NaN/Infinity/oversized numeric abuse; malformed UUID handling; error-leakage assertions; the excluded-surface route assertion.

**Remaining coverage limitation (P3).** The frontend has no component-render tests (no React Testing Library), so accessibility findings in §12 are static-analysis only and no test asserts rendered DOM, heading order or ARIA wiring. Frontend guarantees are enforced by source-scanning assertions, which are weaker than rendering.

**Tests added this stage**

| File | Tests | Purpose |
| --- | --- | --- |
| `backend/tests/integration/test_zz_stage12_acceptance.py` | 69 | PRD-traceable acceptance suite: J1–J9, calculation cases A–E, isolation matrix, exclusions, security regression, error leakage |
| `backend/tests/integration/test_zz_stage12_performance.py` | 2 | NFR-10 beta-scale sanity check |
| `apps/web/lib/research/display.test.ts` | +1 | Asserts the prohibited-language guard is applied to the rendered body |
| `apps/web/lib/portfolio/helpers.test.ts` | +1 | Asserts FR-18 copy exists and is rendered |

---

## 7. Security regression results

All Stage 11 tests remain green, plus the additions below. Every test asserts a **fail-safe** outcome.

**Authentication** — invalid credentials (401, identical to unknown-account response), revoked session replay (401), malformed cookies across five shapes (401), unauthenticated access to eight routes (401 `UNAUTHENTICATED`). Session expiry is enforced in `session_store` (`expires_at <= now` → no principal).

**Authorization (User A → User B)** — every attempt returns **404**, not 403, avoiding resource enumeration:

| Resource | Read | Mutate |
| --- | --- | --- |
| Portfolio | separate book returned | — |
| Holding | — | PATCH 404, DELETE 404 |
| Watchlist | B's list empty | DELETE of A's entry 404 |
| Note | 404 | PATCH 404, DELETE 404 |
| Research artifact | provenance 404; B's lenses `EMPTY` | — |
| Evidence | 404 | — |

After every attempt, User A's data was re-verified intact (quantity, note, watchlist entry).

**CSRF** — evil Origin → 403 `CSRF_REJECTED`; missing Origin with a session cookie → 403 (fail-closed); valid Origin → 201; GET unaffected by a hostile Origin.

**Rate limiting** — login/registration (429 `RATE_LIMITED`, not bypassable by X-Forwarded-For spoofing), research generation (429), and **instrument search (429, newly covered)**. Scoping verified: the search limit does not affect unrelated reads. *Limitation:* limiters are in-process and per-replica, not distributed — a known, documented follow-up carried from Stage 3.

**Input abuse** — `NaN`, `Infinity`, `-Infinity`, `1e400` and 40-digit magnitudes rejected at the schema boundary before reaching the kernel; malformed UUIDs (`not-a-uuid`, `../../etc/passwd`, `0`, `%00`) rejected on four routes; NUL and control characters rejected in symbols and emails; invalid horizons and instrument types rejected.

**Error leakage** — across five error classes, responses were asserted to contain none of: `traceback`, `file "/`, `sqlalchemy`, `psycopg`, `select `, `postgresql://`, `session_secret`, `argon2`, `/Users/`, `site-packages`, or the live session token. The envelope is a stable `{"error": {"code", "message"}}` contract.

---

## 8. Product language and scope-exclusion audit

**Language audit.** Every occurrence of *recommend, recommendation, predict, prediction, buy, sell, hold, target, entry, exit, expected return, guaranteed, certainty, beat the market, signal, forecast* across `apps/web` (excluding `.next` and `node_modules`) and the backend was reviewed and classified.

| Class | Count | Examples |
| --- | --- | --- |
| Benign technical naming | 14 | `e.target.value` (12×), `tsconfig` `"target": "ES2017"` |
| Negation / disclaimer copy | all remaining user-visible | "not investment advice and does not claim certainty"; "does not prescribe entries, exits, or position sizes"; "with sourced evidence, not forecasts"; "No alerts in v0.1." |
| Enforcement code (never rendered) | 2 sites | `PROHIBITED_UI_PATTERNS`, backend `validation.py` patterns |
| **Atlas-generated violations** | **0** | — |

No "Buy"/"Sell"/"Hold" badge, target-price field, expected-return figure, conviction score, or market-beating claim exists. `holding`/`holdings` is used exclusively as an inventory noun; both the backend validator and the UI guard explicitly mask that word family before pattern matching. No user-authored note content was altered or inspected for this audit beyond confirming it is rendered as inert React text.

**Scope-exclusion audit.** No user-facing v0.1 functionality exists for: recommendations, predictions, Decision objects, Market Context dashboard, target prices, entry zones, exit prescriptions, position sizing, portfolio optimisation, historical analogues, paper trading, broker integration, live trading, options, crypto, alerts, social/sharing, billing, multi-portfolio, tax lots, automated corporate actions, real-time streaming quotes, or Level 2.

**No hidden or "coming soon" UI.** Zero `coming soon` matches. Every `disabled` control is an in-flight-request guard, not a feature teaser. Research uses 2-second polling only while a lens is `PENDING` — polling, not streaming; the UI actively downgrades any `LIVE`/`REALTIME` cadence string to "Delayed".

---

## 9. Look-ahead audit

Reviewed: fixture instrument data, market-data history generation, research corpus, research generation, Evidence timestamps, and frontend display.

**What holds today**

- Fixture history sessions are ordered and never postdate the quote as-of (asserted).
- Quote as-of values are derived by subtracting a delay from the current clock, so a quote is never stamped in the future.
- Evidence ordering `source_published_at <= captured_at <= generated_at` holds for all fixture-generated Evidence (asserted).
- The UI never presents a value without its as-of, and stale data is labelled stale rather than relabelled as current.

**Limitation — why this is PARTIAL, not PASS**

1. **Nothing enforces the ordering.** In `research_pipeline.py`, `captured_at` is set to `generated_at = utc_now()`, but `source_published_at` is passed through from the provider **unvalidated**. A production corpus (D7) supplying a mis-dated or future-dated source would persist and display it as Evidence without objection.
2. **The fixture corpus cannot prove the property.** Every corpus snippet shares a single hard-coded constant, `_AS_OF = 2026-08-01T16:00Z`. The ordering assertion passes only because that constant happens to precede the current date. It is frozen, so it exercises no real temporal logic and would invert if the system clock preceded that date.

Per the stage instruction, this is documented as a limitation rather than marked PASS. Recorded as **D-05 (P2)**. It is not a user-facing look-ahead defect today, because no production corpus is wired.

---

## 10. Evidence integrity audit

Path traced: **source → Evidence → Research Artifact → frontend.**

| Property | Result |
| --- | --- |
| Source identity stable | PASS — `source`, `source_type`, `source_url` persisted as columns, returned unchanged across reads |
| Source timestamps stable | PASS — `source_published_at` preserved verbatim from the provider |
| Generated timestamp distinct | PASS — artifact `generated_at` is separate from `source_published_at`; both surfaced |
| Model/prompt version preserved | PASS — carried on both the artifact and each Evidence row; asserted equal |
| Evidence cannot be silently rewritten | PASS (with caveat) — `integrity_hash = sha256(claim \| source_url)` is stored per record and asserted stable; repeated API reads are byte-identical. *Caveat:* the hash is not re-verified on read, so it detects rather than prevents tampering. |
| Provenance remains addressable | PASS — Evidence is individually addressable and bound to its artifact; validation requires each claim to be substring-verified against a supplied source excerpt |

No Evidence graph UI was added, as instructed.

**Finding D-11 (P3):** `research_artifacts.user_id` is nullable with `ON DELETE SET NULL`. Deleting a user orphans their artifacts, and because Evidence is authorised transitively through the artifact's owner, the orphaned Evidence becomes permanently unreachable through the API while remaining in storage. This is an auditability and retention wrinkle to resolve when D10 closes.

---

## 11. Performance sanity check

Not a load test, and no SLA is claimed (NFR-7 forbids one). In-process `TestClient` timings against the fixture provider on the development machine:

| Operation | Approximate |
| --- | --- |
| `GET /portfolio` with **50 holdings** | **14.3 ms** |
| `GET /instruments?query=AAPL` | 5.4 ms |
| `GET /instruments/AAPL` | 4.2 ms |
| `GET /market-data/history/AAPL` (cold: provider generates and persists) | 250.8 ms |
| `GET /watchlist` (6 entries) | 6.7 ms |
| `GET /research/AAPL` (all three lenses) | 4.8 ms |

NFR-10 ("usable within a few seconds for ≤ 50 holdings") is met with a wide margin; the 50-holding snapshot shows no N+1 blow-up. These figures exclude network, browser rendering and production vendor latency, which will dominate once D3 closes. Loose regression ceilings are asserted in `test_zz_stage12_performance.py` to catch an order-of-magnitude regression without encoding a performance promise.

---

## 12. Accessibility audit

Practical audit only. **No WCAG conformance is claimed or certified.**

**Working:** semantic landmarks (`header`/`nav`/`main`/`footer`); `aria-label` and `aria-current="page"` on primary nav; a global `:focus-visible` outline; every form input has an associated `<label>` (search uses a visually-hidden one); `role="alert"` on every error path and `role="status"` on loading/empty states; `<button>` for actions and `<Link>` for navigation with no `div onClick` anywhere; `scope="col"` on holdings table headers with a horizontal-scroll container; the chart is a `<figure>`/`<figcaption>` with `role="img"` and a descriptive label plus first/last close in text.

**Documented limitations (D-09, P3):**

1. No "Skip to content" link; `<main>` has no `id` or `tabIndex`, so keyboard users traverse the full nav on every page.
2. The holdings table has no `<caption>` or accessible name.
3. Heading-level skips: the portfolio summary block uses styled `<div>`s where headings belong; the instrument page styles some `h2`s as the page title, so visual and semantic levels diverge; the populated watchlist has no `h2`.
4. Error regions are conditionally mounted rather than persistent `aria-live` containers, so an error changing from one message to another may not re-announce.
5. No focus management after destructive actions — deleting a note, holding or watchlist row unmounts the focused button and focus falls back to `<body>`.
6. Responsive coverage is thin: only 2 of 7 stylesheets contain media queries; the 10-column holdings table relies solely on horizontal scroll on mobile.
7. `window.confirm` is used for note deletion, inconsistent with the app's in-page error patterns.
8. No `error.tsx` or `not-found.tsx` route boundaries (**D-12, P3**).
9. The chart has no data-table fallback for assistive technology.

---

## 13. API contract audit

Response shapes and error codes are internally consistent, with a stable `{"error": {"code", "message", ["details"]}}` envelope, UUID identifiers throughout, and no undocumented mutations. Ownership failures uniformly return 404 rather than 403, which is a deliberate anti-enumeration choice.

**Inconsistencies found (D-10, P3 — cosmetic, no product impact):**

1. Same class of error, two statuses: `UNSUPPORTED_INSTRUMENT` is **404** while `INVALID_HORIZON` is **422**.
2. `DELETE /portfolio/holdings/{id}` returns **200 with a body**, whereas watchlist and notes DELETE return **204**.
3. Seven distinct 404 code spellings (`NOT_IN_UNIVERSE`, `NO_DATA`, `HOLDING_NOT_FOUND`, `WATCHLIST_ITEM_NOT_FOUND`, `NOTE_NOT_FOUND`, `ARTIFACT_NOT_FOUND`, `EVIDENCE_NOT_FOUND`).
4. `NOT_IN_UNIVERSE` message text and `details` differ between the research module and every other module.
5. Watchlist DELETE takes `{id_or_symbol}` while portfolio and notes DELETE take strict UUIDs, so a watchlist item cannot be removed by its own id.
6. `FORBIDDEN` exists in the error map but is never produced by application code.

The API was **not** expanded to make the audit easier.

---

## 14. Defects and severity classification

### P0 — Release blocker

**None.** No security, privacy, data-integrity or major PRD violation was found.

### P1 — Must fix before v0.1 acceptance

| ID | Defect | Status |
| --- | --- | --- |
| D-01 | **FR-18 not implemented.** No copy anywhere told the user they are responsible for updating quantities after splits and similar corporate actions. A mandatory functional requirement was entirely absent. | **FIXED** — `PORTFOLIO_CORPORATE_ACTIONS_NOTE` added and rendered on the portfolio page and empty state; regression test added. Wording is provisional pending D14. |

### P2 — Should fix

| ID | Defect | Status |
| --- | --- | --- |
| D-02 | UI prohibited-language guard implemented and unit-tested but never applied to the rendered research body — the last-line AC-4 guardrail was inert. | **FIXED** — wired into the render gate with an explicit withheld state and a wiring test. |
| D-03 | Test suite not hermetic: five tests asserted global row counts and failed against any database containing pre-existing data (reproduced: 5 failures on the dev database, 0 on a clean one). | **FIXED** — assertions scoped to the entity under test; suite now green on both databases. |
| D-04 | AC-3 / FR-4: the *no-certainty* clause is footer-only on the three authenticated data screens. The research pane carries adjacent not-advice copy, so the spirit of AC-3 is met, but the criterion's wording is not fully satisfied. | **FIXED (2026-08-28, post-D14)** — D14 closed as option A; an in-shell framing banner now renders above main content on every screen. Verified in the running application and covered by regression tests. See §18. |
| D-05 | NFR-13: nothing validates `source_published_at` against capture/generation time; the fixture corpus uses one frozen constant, so look-ahead protection is unproven. | **OPEN** — must close before a production corpus lands (D7). |
| D-06 | Instrument-search rate limit had no regression test. | **FIXED** — test added. |

### P3 — Later improvement

| ID | Defect | Status |
| --- | --- | --- |
| D-07 | Evidence provenance UI shows source names but renders no `source_url`, though the API supplies it — limits verifiability. | OPEN |
| D-08 | `FAILED` and `REJECTED` research collapse into one UI branch offering "Retry", so a validation refusal is indistinguishable from a transient outage. | OPEN |
| D-09 | Accessibility gaps (§12): no skip link, no table caption, heading-level skips, no post-action focus management, thin responsive coverage. | OPEN |
| D-10 | API contract inconsistencies (§13). | OPEN |
| D-11 | Deleting a user orphans research artifacts and permanently unreachable Evidence (`ON DELETE SET NULL`). | OPEN — revisit with D10 |
| D-12 | No `error.tsx` / `not-found.tsx` route boundaries in the Next.js app. | OPEN |
| D-13 | The research egress denylist does not scan `facts.extra`; no current caller populates it. | OPEN |
| D-14 | Rate limiters are in-process per replica, not distributed. | OPEN — carried from Stage 3 |
| D-15 | No component-render tests, so accessibility and DOM guarantees rest on static source scanning. | OPEN |

No failure is hidden behind "known limitations": every item above is classified, and the two PARTIAL requirements caused by D-04 and D-05 are reflected in the matrix rather than rounded up to PASS.

---

## 15. Complete validation results

| Check | Command | Result |
| --- | --- | --- |
| Backend lint | `ruff check atlas tests` | PASS |
| Backend format | `ruff format --check atlas tests` | PASS — 169 files |
| Backend types | `mypy atlas` | PASS — no issues in 134 source files |
| Backend tests (dev DB) | `pytest` | **365 passed** |
| Backend tests (clean DB) | `pytest` | **365 passed** |
| Backend tests (clean DB, re-run) | `pytest` | **365 passed** |
| Frontend lint | `npm run lint` | PASS — no warnings or errors |
| Frontend types | `npm run typecheck` | PASS |
| Frontend unit tests | `npm run test:unit` | **43 passed**, 0 failed |
| Frontend production build | `npm run build` | PASS — 8 routes compiled |
| Alembic current | `alembic current` | `0002_stage2_research_foundation (head)` |
| Alembic heads | `alembic heads` | single head, no branches |
| Clean migration from empty DB | `alembic upgrade head` | PASS |
| Docker Compose config | `docker compose config` | PASS |

Backend tests: 294 → **365** (+71). Frontend tests: 41 → **43** (+2).

---

## 16. Unresolved product decisions

These remain **explicitly unresolved**. Stage 12 closed none of them and invented no answers.

> **Addendum (2026-08-28, after this stage closed):** the Product Owner
> subsequently closed **D14, D3, D4 and D7**. See §18 and
> `docs/decisions/PRODUCT-OWNER-DECISIONS.md`. The rows below are the Stage 12
> snapshot; rows for those four IDs are annotated but not deleted, to preserve the
> record. **All other IDs in this table remain open.**

| ID | Decision | Effect on acceptance |
| --- | --- | --- |
| D3 | Market-data vendor and freshness | All market data is fixture data. Production data quality is unproven. **Closed 2026-08-28 as delayed data; vendor still unselected, so this effect stands.** |
| D4 | Instrument universe cutoff | Universe is a 7-symbol engineering fixture. **Closed 2026-08-28 as all major-exchange US common stocks and ETFs, subject to vendor coverage; the fixture-universe caveat stands until a vendor exists.** |
| D5 | Whether cash is a first-class holding | Weights are equity/ETF-only; "100% invested" bias unaddressed. |
| D6 | Cost basis required vs optional; average vs lots | Implemented as optional average cost (proposed fallback). |
| D7 | AI corpus for v0.1 | Fixture corpus only. Blocks D-05 resolution. **Closed 2026-08-28 as structured market/fundamental data + SEC filings (no news); D-05 must close before a real filings corpus is ingested.** |
| D8 | Any alerting in v0.1 | Default (none) implemented. |
| D9 | Auth identity provider | Email/password + server sessions is the Tech Spec deferred fallback. |
| D10 | Evidence/artifact retention | No retention policy implemented; retained indefinitely per the default proposal. See D-11. |
| D11 | Benchmark for portfolio snapshot | None implemented. |
| D12 | Geographic eligibility | No geo claims made. |
| D13 | North-star metric | Not implemented. |
| D14 | Name and legal framing of the product | **Directly blocks D-04.** All framing copy is provisional. **Closed 2026-08-28 as option A (informational research tool, not investment advice); D-04 fixed and AC-3 is now PASS — see §18.** |
| D16 | Market Context contents and first stage | Not implemented (correct for v0.1). |
| D17 | Whether holdings/notes may go to a third-party LLM | Fallback implemented: notes and cost basis never leave Atlas; enforced by an egress denylist. |
| D18 | Canonical instrument identifier for options/crypto | Extensible type column retained; not closed. |

Also still open from PRD §21: remaining §6 assumptions have not been formally accepted or replaced.

---

## 17. Residual risks and final verdict

### Residual risks

1. **Fixture-shaped confidence (highest).** Every data-dependent PASS was produced against fixture providers. The system's *honesty machinery* is proven; the *data* is not real. R5 and R6 remain live until D3, D4 and D7 close.
2. **Look-ahead joint unguarded (D-05).** The first production corpus could introduce look-ahead without tripping any check.
3. **Framing pending D14 (D-04).** Legal framing copy is provisional; AC-3 cannot be fully satisfied until the owner sets the wording and placement.
4. **In-process rate limiting.** Multi-replica deployment weakens the limits materially (relevant at Stage 13).
5. **Accessibility unverified at DOM level.** Static analysis only; a real screen-reader pass has not been performed.
6. **Evidence integrity is detective, not preventive.** The hash is stored but not re-verified on read.
7. **Retention undefined (D10).** Evidence grows without bound and user deletion orphans it.

### Final acceptance verdict

## CONDITIONAL ACCEPT

The Research Foundation genuinely satisfies the v0.1 PRD's mandatory behaviour. All 25 acceptance criteria pass or partially pass with no failures; J1–J9 are demonstrable end to end; deterministic calculations are provably outside the LLM; cross-user isolation is complete across every owned resource; excluded capabilities are absent with no hidden or "coming soon" surfaces; and the product degrades honestly rather than fabricating identity, quotes, research or sources.

The single P1 defect (FR-18, a genuinely missing mandatory requirement) was fixed and covered by a regression test during this stage. No P0 defect exists.

Acceptance is **conditional** because:

- **AC-3 / FR-4 remain PARTIAL** pending **D14** — a product decision, not an engineering gap. This is deliberately left unresolved rather than silently closed.
- **NFR-13 remains PARTIAL** — look-ahead protection is unenforced and unprovable from frozen fixture data (D-05). This must close before a production corpus lands.
- **NFR-11 remains PARTIAL** — documented accessibility gaps (D-09).
- The build is acceptable as a **private-beta Research Foundation on fixture data only**. It is *not* acceptable as a production product until **D3, D4, D7, D9 and D17** close, because no assertion here proves production data quality.

This verdict is not derived from the green test suite. It is derived from requirement-by-requirement evidence, and it is downgraded from ACCEPT specifically because two PRD-mandated properties could not be honestly proven.

### Recommended next step

**Human product-owner review of this document**, then close **D14** (unblocks D-04 and AC-3) and **D3/D4/D7** (unblock real data and D-05). Only after that should **Stage 13 (Railway deployment)** begin.

Per PRD §17, a build meets v0.1 only if **all** acceptance criteria pass. AC-3 is PARTIAL, so **v0.1 is not yet formally met** — the remaining work is a product decision (D14) rather than engineering.

**Do not begin Quantitative Intelligence or any post-v0.1 stage.**

---

## 18. Addendum — AC-3 re-verification after D14 (2026-08-28)

**Trigger.** After this stage closed, the Product Owner closed four PRD §7 items:
**D14 = A** (informational research tool, not investment advice), **D3 = B**
(delayed data, no vendor selected), **D4 = B** (all major-exchange US common
stocks and ETFs, subject to vendor coverage) and **D7 = B** (structured
market/fundamental data + SEC filings, no news). Recorded in
`docs/decisions/PRODUCT-OWNER-DECISIONS.md`. No other decision was closed.

**Scope of this addendum.** Re-verification of the single acceptance criterion
that was blocked on D14 (AC-3, and FR-4 with it). No new product capability. No
change to any other requirement status.

### What the criterion requires

> AC-3 (PRD §17.3): *given any authenticated app shell, not-advice and
> no-certainty framing is visible without hunting through a legal-only footer maze
> (footer-only is insufficient if the research pane can be read without seeing it
> at least once per session).*

### Pre-change state (as recorded in §5, D-04)

Framing was rendered in the `AppShell` **footer** on every screen, plus
pane-level not-advice copy on the research pane. The *no-certainty* clause was
footer-only on the three authenticated data screens — insufficient under the
criterion's explicit footer-only exclusion.

### Minimum change made

| File | Change |
| --- | --- |
| `apps/web/lib/framing.ts` | Reworded framing to the D14 = A vocabulary ("informational research tool"); removed the "provisional pending D14" hedges; added `FRAMING_BANNER` (one-line in-shell copy); stated delayed-data honesty per D3 without naming a vendor |
| `apps/web/components/AppShell.module.css` | Added `.banner` style |
| `apps/web/components/AppShell.tsx` | Renders `FRAMING_BANNER` between the header and `<main>` — above the content on every screen, footer retained |
| `apps/web/lib/portfolio/helpers.ts` | Removed the "provisional pending D14" comment on the FR-18 copy (wording is now final, unchanged text) |
| `apps/web/lib/framing.test.ts` | Added three regression tests: D14 vocabulary (no "decision support", no "provisional"/"D14" hedges), AC-3 banner rendered outside the footer, D3 delayed-not-live wording |

Nothing else was changed. No backend change was required.

### Verification against the rendered application

Verified with both servers running (FastAPI on `:8000`, Next.js on `:3000`,
Postgres 16 via Compose, fixture providers), against a freshly registered
account, by driving a real browser and inspecting the rendered accessibility tree
plus screenshots **without scrolling**:

| Screen | Framing above main content | Footer framing retained |
| --- | --- | --- |
| `/` (home) | PASS | PASS |
| `/instruments` | PASS | PASS |
| `/watchlist` | PASS | PASS |
| `/portfolio` | PASS | PASS |
| `/instruments/AAPL` (research pane) | PASS | PASS |

Rendered banner text: *"Informational research tool — not investment advice, and
no certainty about future market movements."*

Visible-copy scan on the rendered pages found no occurrence of "provisional",
"D14" or "decision support". "live" and "real-time" occur only in negating copy
("never live or real-time"), consistent with D3 and AC-9.

### Resulting status changes

| Item | Before | After |
| --- | --- | --- |
| AC-3 | PARTIAL | **PASS** |
| FR-4 | PARTIAL | **PASS** |
| D-04 | OPEN | **FIXED** |
| AC totals (25) | PASS 24 · PARTIAL 1 | **PASS 25 · PARTIAL 0** |
| Overall totals (83) | PASS 79 · PARTIAL 4 | **PASS 81 · PARTIAL 2** (NFR-11, NFR-13) |

### Verdict after this addendum

Still **CONDITIONAL ACCEPT**, and the condition has changed:

- AC-3/FR-4 no longer block. **All 25 acceptance criteria now PASS**, so the PRD
  §17 "all AC pass" gate is met.
- **NFR-13 remains PARTIAL** (D-05: `source_published_at` is unvalidated). This is
  now more urgent, not less: D7 has closed in favour of a real SEC-filings corpus,
  and D-05 must close **before** any real filings are ingested.
- **NFR-11 remains PARTIAL** (accessibility gaps, D-09).
- Every data-dependent PASS is still fixture-shaped. D3 closed the *freshness*
  question but **not** vendor selection, so production data quality remains
  unproven.
- **D5, D6, D8, D9, D10, D11, D12, D16, D17 and D18 remain open** and were not
  touched.

**Stage 13 (Railway deployment) has not been started and is not authorised by this
addendum.**

---

## 19. Remediation note — Stage 12.1 (2026-08-28)

**Additive only.** Sections 1–18 above are the Stage 12 acceptance snapshot as
taken, and are deliberately left unedited: the statuses, counts and verdicts
recorded there remain the historical record of what was true at that time. This
section records what changed afterwards. See
`docs/engineering/STAGE-12.1-ACCEPTANCE-CLEANUP.md` for the full remediation
report.

Stage 12.1 was a defect/remediation pass on the existing v0.1 — not a new stage,
not a scope expansion. It closed **no** product decision.

**Defect status changes**

| ID | Status in §14 | Status after Stage 12.1 |
| --- | --- | --- |
| D-03 | FIXED (incompletely — see below) | **FIXED** — the original fix scoped five assertions but left the job queue unscoped; 8 tests still failed against a non-empty database. Now closed with an artifact-scoped queue-draining helper. |
| D-05 | OPEN | **FIXED** — `source_published_at <= captured_at` is enforced deterministically at the Evidence/research boundary (`atlas.modules.evidence.domain.temporal`), with defined behaviour for missing, malformed, naive, timezone-differing, equal and future-dated timestamps. 21 new tests. No publication timestamp is invented and `captured_at` is never substituted. |
| D-09 | OPEN | **REDUCED, still OPEN** — 6 of 9 findings fixed, 1 partially. Skip link, table caption, named scrollable region, labelled summary section, persistent `aria-live` regions, post-delete focus management, chart data-table fallback, small-screen breakpoints. |
| D-12 | OPEN | **FIXED** — `error.tsx` and `not-found.tsx` route boundaries added, inside the app shell, leaking no error internals. |
| D-11, D-13, D-14, D-15 | OPEN | **still OPEN** — untouched. |

**Requirement status changes**

| Item | In §5 / §18 | After Stage 12.1 |
| --- | --- | --- |
| NFR-13 (Look-ahead) | PARTIAL | **PASS** — the ordering is now enforced, not merely observed in fixture data. |
| NFR-11 (Accessibility) | PARTIAL | **PARTIAL** (unchanged status, materially improved) — three items remain, documented as out of v0.1 scope rather than marked PASS. |
| Overall totals (83) | PASS 81 · PARTIAL 2 | **PASS 82 · PARTIAL 1** (NFR-11) |

**Corrections to statements in §6 and §14 of this document**

1. §6 item 4 ("Five tests asserted global row counts … They are now scoped to the
   entity under test") and the §14 D-03 row ("suite now green on both databases")
   were **accurate for the assertions audited but incomplete**. The global job
   queue was not covered: `_process_jobs(...) == N`, bare `claim_next()`, and
   `assert claim_next(...) is None` remained database-global. Reproduced in
   Stage 12.1 as 8 failures / 378 passes on the development database.
2. §9's look-ahead limitation is superseded by the enforcement described above.
   The second limitation it records (the fixture corpus uses one frozen `_AS_OF`
   constant and so exercises no temporal logic) **still stands** and is carried
   forward as a residual risk.

**Development-database residue** named in §16/§17 was inventoried and removed:
the `ac3check2026@example.com` account, the pending `research.generate` job, and
the verification-only Evidence are gone; the 7 seeded fixture instruments are
preserved. No database contents were committed.

**Verdict.** Still **CONDITIONAL ACCEPT**, with one fewer condition: NFR-13 no
longer blocks. The remaining conditions are product decisions — vendor selection
under D3, plus D9 and D17 — and the standing caveat that every data-dependent
PASS is fixture-shaped. **Stage 13 remains unstarted and unauthorised.**
