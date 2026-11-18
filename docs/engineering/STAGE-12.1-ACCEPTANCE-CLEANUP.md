# Stage 12.1 — Acceptance Cleanup

**Date:** 2026-08-28
**Type:** Defect remediation pass on the existing v0.1. **Not a product stage.**
No new product capability, no scope expansion, no vendor selection, no real SEC
ingestion, no Stage 13 work.

**Authoritative inputs:** `docs/product/PRD-v0.1.md`,
`docs/decisions/ADR-001-initial-architecture.md`, the Technical Specification,
`docs/engineering/IMPLEMENTATION-PLAN-v0.1.md`,
`docs/decisions/PRODUCT-OWNER-DECISIONS.md`,
`docs/engineering/STAGE-12-ACCEPTANCE-TESTING.md`,
`docs/engineering/STAGE-11-SECURITY-HARDENING.md`, `AGENTS.md`.

The PRD and ADR-001 were **not** modified. The Stage 12 acceptance snapshot was
preserved and only appended to (§19 of that document).

**Scope, as four defects:** D-05 (NFR-13 look-ahead unenforced), D-03 residue
(test non-hermeticity), development-database residue, and the D-09 accessibility
findings behind NFR-11 PARTIAL.

---

## 1. D-05 — the finding

Stage 12 recorded **D-05 (P2)** and held **NFR-13 at PARTIAL**:

> Nothing enforces the ordering. In `research_pipeline.py`, `captured_at` is set
> to `generated_at = utc_now()`, but `source_published_at` is passed through from
> the provider **unvalidated**. A production corpus (D7) supplying a mis-dated or
> future-dated source would persist and display it as Evidence without objection.

Two concrete gaps:

1. **No enforcement.** `SqlAlchemyEvidenceRepository.create` accepted any
   `source_published_at` — including a value after `captured_at`, a naive
   datetime, or a non-datetime — and persisted it verbatim.
2. **Unprovable from fixtures.** Every corpus snippet shares one frozen constant
   (`_AS_OF = 2026-08-01T16:00Z`), so the Stage 12 ordering assertion exercised
   no temporal logic and would invert if the system clock preceded that date.

**Why it had to close now.** POD D7 closed on 2026-08-28 as *structured
market/fundamental data plus SEC filings*, and that decision states explicitly
that D-05 **must close before a real filings corpus is ingested**. This pass
closes the enforcement gap while leaving the SEC provider unimplemented.

---

## 2. The fix

A new deterministic domain module owns the invariant, and it is enforced at the
Evidence/research boundary — **not** in an LLM prompt, and not per provider.

| File | Change |
| --- | --- |
| `backend/atlas/modules/evidence/domain/temporal.py` | **New.** `validate_source_timestamps()` plus the closed set of reason codes and `SourceTimestampAssessment`. |
| `backend/atlas/modules/evidence/domain/errors.py` | Added `EvidenceTemporalError(reason)` carrying a stable code and no provider text. |
| `backend/atlas/modules/evidence/domain/__init__.py`, `.../evidence/__init__.py` | Re-exports. |
| `backend/atlas/infrastructure/evidence/sqlalchemy_repository.py` | `create()` validates before constructing the row. Single persistence choke point: **no** Evidence can reach storage unvalidated, whatever the caller. |
| `backend/atlas/application/research_pipeline.py` | Validates the **entire** proposed Evidence set before writing any row; on violation the artifact is marked `REJECTED` with reason codes and mints zero Evidence. |

Two layers, deliberately:

- The **pipeline** gate makes the failure a clean, user-visible `REJECTED`
  artifact with no partial write.
- The **repository** gate is defence in depth for any future writer (including
  the eventual SEC provider) that bypasses the pipeline.

**What the fix does not do.** It does not invent a publication timestamp, does
not substitute `captured_at` for a missing one, and does not implement the SEC
ingestion provider.

---

## 3. The timestamp invariant

**Core rule**, evaluated in UTC whenever the source publication timestamp is
known:

```
source_published_at <= captured_at
```

Defined behaviour for every edge case:

| Case | Behaviour | Reason code |
| --- | --- | --- |
| `source_published_at` **before** `captured_at` | **Accept.** `provenance_complete = True`. | — |
| Timestamps **equal** | **Accept.** Publication at the capture instant is not look-ahead. | — |
| `source_published_at` **missing** (`None`) | **Accept**, persisted as `NULL`, `provenance_complete = False`. The gap stays visible; `captured_at` is never substituted. | — |
| `source_published_at` **malformed** (string, `date`, int, arbitrary object) | **Reject.** A `date` alone cannot be ordered against an instant without inventing a time of day. | `source_published_at_malformed` |
| `source_published_at` **naive** (no timezone) | **Reject.** Assuming UTC would silently move a boundary-case source across the capture instant. Rejected *even when* assuming UTC would have passed. | `source_published_at_not_timezone_aware` |
| `source_published_at` **after** `captured_at` | **Reject.** This is the look-ahead case. | `source_published_after_capture` |
| **Timezone differences** | Both values converted with `astimezone(UTC)` before comparison, so wall-clock digits never decide the ordering. | — |
| `captured_at` missing / malformed / naive | **Reject.** Atlas controls this value; a bad one means the writer is broken. | `capture_timestamp_missing`, `capture_timestamp_malformed`, `capture_timestamp_not_timezone_aware` |

**Error safety.** `EvidenceTemporalError` carries only a code from the closed set
`EVIDENCE_TEMPORAL_REASONS`. No provider payload, path, or excerpt is included,
so reasons are safe to persist in `validation_errors` and to surface. A test
asserts this explicitly.

**Where it lives.** `atlas.modules.evidence.domain.temporal` — pure domain code,
no I/O, no LLM. Consistent with AGENTS.md ("keep deterministic calculations
outside LLMs") and the Tech Spec module boundaries.

---

## 4. Tests proving the invariant

**Unit — `backend/tests/unit/test_evidence_temporal.py` (15 tests)**

Accepted: published-before-capture; equal timestamps; missing timestamp (asserts
`source_published_at is None` and `provenance_complete is False`, i.e. no
substitution); genuinely-equal instants expressed in two different offsets
(`+01:00` vs `-04:00`).

Rejected: published-after-capture; four malformed shapes (ISO string, `date`,
epoch int, bare object); naive publication timestamp; a timezone case where the
wall clock looks earlier but the UTC instant is five hours of look-ahead;
missing / malformed / naive `captured_at`. Plus an assertion that the error
message leaks no provider text.

**Integration — `backend/tests/integration/test_stage12_1_evidence_temporal.py` (6 tests)**

- Repository rejects a future-dated source **and persists nothing** (verified by
  querying for the instrument afterwards).
- Repository rejects a naive `source_published_at`.
- Repository persists a missing timestamp as `NULL` with `captured_at` intact.
- Repository accepts equal timestamps.
- **Pipeline end to end:** with the corpus monkeypatched to emit a source dated
  30 days in the future, the artifact settles as `REJECTED`, the stored reasons
  start with `source_published_after_capture`, **zero** Evidence rows exist for
  that artifact, and the user-facing lens shows a non-READY status with no body
  and `evidence_ids == []`.
- **Healthy path unchanged:** a READY artifact still links ≥1 Evidence row, and
  every row satisfies `source_published_at <= captured_at <= generated_at`.

Every assertion is scoped to rows the test created, so the file is reliable on
both an empty and a populated database.

The pre-existing Stage 12 assertion
`test_j7_look_ahead_source_precedes_capture_precedes_generation` was kept as-is.

---

## 5. Test-hermeticity finding

Stage 12 recorded **D-03** as FIXED, but the AC-3 re-verification exposed that
the fix was incomplete: the suite still failed against a database containing
unrelated rows.

**Reproduced.** Against the development database as found (one pending
`research.generate` job, plus older smoke accounts): **8 failures, 378 passed.**

| Failing test | Cause |
| --- | --- |
| `test_stage8_research.py::test_generate_process_retrieve_provenance` | `_process_jobs(...) == 1` — `process_one` claimed the *residual* job, not the test's; the count assertion then failed. |
| `::test_three_horizons_distinct` | `_process_jobs(...) == 3` — same, off-by-residue. |
| `::test_provider_failure_marks_failed` | same |
| `::test_retry_idempotency_no_duplicate_evidence` | same |
| `::test_ownership_isolation` | same |
| `::test_validation_failure_rejects_without_ready_evidence` | `jobs.claim_next(...)` then `assert claimed.id == job.id` — a global claim can return a foreign job. |
| `::test_job_claim_safe` | `assert jobs.claim_next(...) is None` — asserted the **global** queue was empty. |
| `test_stage11_security.py::test_user_b_cannot_access_user_a_evidence` | `assert process_one(...) is True` processed the residual job, so user A's artifact never became READY. |

**Root cause.** The job queue is global. `claim_next` has no notion of "my" job,
so any test that asserted *how many* jobs were processed, or that the first
claimed job was its own, was really asserting that the whole database was empty.

Additional latent hazards found by audit (not failing at the time, but the same
class):

- `test_stage4_instruments_market_data.py` — three unscoped `count(*)` queries
  over `market_data.*`, and a `ORDER BY observed_at DESC LIMIT 1` that picked the
  newest quote in the **entire table** rather than the MSFT quote just fetched.
- `test_stage11_security.py:71` — hard-coded `known@example.com`, which collides
  with residue on the unique email index.
- Stage 10 / Stage 12 suites used `_process_jobs(...) >= 1`, which only passed by
  luck of the drain limit and could leave the artifact under test still PENDING.

---

## 6. Hermeticity fixes

**No assertion was weakened to make a test pass.** Each rewrite still proves the
original behaviour; only the *scope* of the query changed.

| File | Fix |
| --- | --- |
| `backend/tests/integration/job_helpers.py` | **New.** `process_until_settled(session, artifact_id)` drains the queue until *that artifact* reaches a terminal state, processing and ignoring unrelated jobs. Returns the artifact status — deliberately **not** a processed-job count, since returning one would reintroduce the dependency. `job_for_artifact()` looks a job up by its idempotency key. |
| `test_stage8_research.py` | Five `_process_jobs(...) == N` assertions replaced with `_settle(...) == ARTIFACT_STATUS_READY/FAILED` — a *stronger* assertion (it names the expected outcome, not a queue depth). Two global `claim_next` calls replaced with `jobs.get_by_id(...)`. `test_job_claim_safe` now drains the queue first (with a 100-iteration guard that would itself catch a re-claiming bug) and then proves the real invariant: a claimed job transitions to RUNNING and cannot be claimed twice. |
| `test_stage11_security.py` | Evidence-isolation test now settles user A's own artifact instead of calling `process_one` once. `known@example.com` / `missing@example.com` replaced with `uuid4`-suffixed addresses. |
| `test_stage4_instruments_market_data.py` | Three `count(*)` queries scoped to the AAPL instrument id; the timestamp-window test scoped to the MSFT instrument id. The upsert assertion (`hist_count2 == hist_count`) is retained — now meaningful, because it compares a per-instrument count. |
| `test_zz_stage10_journeys.py`, `test_zz_stage12_acceptance.py`, `test_zz_stage12_performance.py` | `_process_jobs(...) >= 1` and bare `process_one(...)` replaced with artifact-scoped settling asserting the expected terminal status (`READY`, or `{FAILED, REJECTED}` for the deliberately-unsourced instrument). |

Techniques used, in the order preferred by the remediation brief: assertions
scoped to records created by the test; unique identifiers (`uuid4` emails and
symbols); reliance on the existing per-test connection-level transaction
rollback in `conftest.py`.

**Result:** 386 passed, 0 failed on the previously-failing database.

---

## 7. Development-database cleanup

**Tooling added** (development only; no database contents are committed):

- `backend/scripts/inspect_dev_db.py` — read-only inventory. Prints no password
  hashes and no note bodies.
- `backend/scripts/clean_dev_verification_residue.py` — dry-run by default
  (`--apply` to commit). Selects rows only for throwaway verification accounts,
  by explicit email prefix allowlist (`e2e-`, `stage6-`, `stage10-`, `smoke-`,
  `sec-`, `ac3check`) or exact `--email`. Every non-matching account is printed
  as `PRESERVED`.

**Inventory before cleanup.** All nine accounts present were verification
throwaways from browser smoke runs, manual security checks, and the AC-3
spot-check. No legitimate Atlas development user data existed. The three items
named in the Stage 12 report were all present:

| Stage 12 report item | Found |
| --- | --- |
| one pending `research.generate` job | job `1a7860b0…`, artifact `e6b65b6d…` |
| throwaway account `ac3check2026@example.com` | user `b5649477…`, created 08:23:18Z |
| Evidence generated during verification | 2 rows on artifact `7e8df9d8…` from the manual Stage 11 security smoke |

**Deletion order** matters and is encoded in the script. Because
`research_artifacts.user_id` and `evidence.generated_artifact_id` are
`ON DELETE SET NULL` (defect **D-11**), deleting a user *first* would orphan
Evidence rather than remove it. Children are therefore deleted deepest-first:
artifact↔evidence links → Evidence → queued jobs → artifacts → notes → watchlist
→ holdings → portfolios → sessions → users, followed by an orphan sweep for rows
already detached by an earlier deletion.

**Applied:** 2 links, 2 Evidence, 2 jobs, 3 artifacts, 1 note, 1 watchlist item,
3 holdings, 4 portfolios, 9 sessions, 9 users. Orphan sweep found 0 of each.

**Post-cleanup verification** (`inspect_dev_db.py`):

| Check | Result |
| --- | --- |
| No throwaway account remains | PASS — `users` = 0 rows |
| No verification-only pending job remains | PASS — `jobs` = 0 rows |
| No verification-only Evidence remains | PASS — `evidence` = 0 rows |
| Research artifacts | 0 |
| Holdings / watchlist / notes / sessions | 0 / 0 / 0 / 0 |
| **Legitimate data preserved** | PASS — the **7 seeded fixture instruments** are untouched, as is all market-data quote/history |

**Deliberate scope note.** The two Evidence rows belonged to a `smoke-` account
from the manual Stage 11 security check rather than to the AC-3 browser session
(whose artifact never left PENDING and so minted no Evidence). Deleting Evidence
while keeping its owning account and artifact would leave an incoherent graph, so
the whole verification-account set was removed. Nothing outside that set was
touched.

---

## 8. Accessibility findings reviewed

The nine D-09 limitations from Stage 12 §12, re-reviewed and classified.
**No WCAG conformance is claimed or certified.** The UI was not redesigned.

| # | Stage 12 finding | Verdict |
| --- | --- | --- |
| 1 | No "Skip to content" link; `<main>` has no `id`/`tabIndex` | **FIXED** |
| 2 | Holdings table has no `<caption>` or accessible name | **FIXED** |
| 3 | Heading-level skips (portfolio summary uses styled `div`s; populated watchlist has no `h2`; instrument page styles some `h2`s as page titles) | **PARTIALLY FIXED** — summary and watchlist fixed; the instrument-page styling divergence is left open (see below) |
| 4 | Error regions conditionally mounted, so a changed message may not re-announce | **FIXED** |
| 5 | No focus management after destructive actions | **FIXED** |
| 6 | Thin responsive coverage; 10-column table relies on horizontal scroll | **PARTIALLY FIXED** |
| 7 | `window.confirm` used for note deletion | **NOT FIXED — documented, see §12** |
| 8 | No `error.tsx` / `not-found.tsx` route boundaries (**D-12**) | **FIXED** |
| 9 | Chart has no data-table fallback | **FIXED** |

---

## 9. Accessibility fixes

| File | Change |
| --- | --- |
| `apps/web/components/AppShell.tsx` | "Skip to main content" link as the first element, before the header; `<main id="main-content" tabIndex={-1}>` as its target. Framing banner position unchanged (still above `<main>`, footer retained). |
| `apps/web/components/AppShell.module.css` | `.skipLink` visible only on focus; `.main:focus` suppresses a stray outline on programmatic focus while `.main:focus-visible` keeps a keyboard outline. |
| `apps/web/app/portfolio/page.tsx` | `<caption>` naming the holdings table (visually hidden); the horizontal-scroll container is now `role="region"` + `aria-label="Holdings table (scrollable)"` + `tabIndex={0}` so a scrollable region is keyboard-reachable and named; the summary block became a `<section aria-labelledby>` with a real (visually hidden) `<h2>` instead of an `aria-label` on a bare `div`, which assistive technology does not expose; persistent `aria-live` error and status containers; focus moves to a status message after a holding is deleted. |
| `apps/web/app/watchlist/page.tsx` | `<h2>Followed instruments</h2>` for the populated list; persistent `aria-live` containers; focus moves to a status message after removal. |
| `apps/web/app/instruments/[symbol]/page.tsx` | Persistent `aria-live` containers for the notes section; focus moves to a "Note deleted." status after deletion. |
| `apps/web/components/PriceHistoryChart.tsx` / `.module.css` | `<details>` disclosure rendering every close as a real `<table>` with `scope="col"` headers and a caption — a non-visual equivalent for the `role="img"` SVG, which conveys shape only. |
| `apps/web/app/not-found.tsx` | **New.** Unknown routes render inside the app shell (framing retained) and state that no stored data changed. |
| `apps/web/app/error.tsx` | **New.** Route error boundary with `role="alert"`; deliberately does **not** render the error object, so internals cannot leak. Tests assert `{error.message}` / `{error.stack}` are absent. |
| `apps/web/app/instruments/instruments.module.css` | Small-screen breakpoint: the fixed `8rem` detail-label column collapses to one column; the search row stacks; long research/note text is allowed to wrap. |
| `apps/web/app/portfolio/portfolio.module.css` | Small-screen breakpoint: row actions stack; summary text scales. |
| `apps/web/lib/a11y.test.ts` | **New — 14 regression tests** covering skip link placement, focus target, table caption and named scroll region, labelled summary section, persistent live regions on all three pages, post-delete focus handling, watchlist heading, chart data table, both route boundaries, and the no-leak assertion. Registered in `package.json` `test:unit`. |

**Honest limitation on these tests.** They are source-scanning assertions,
matching the repository's existing frontend test strategy (`lib/framing.test.ts`).
**D-15 remains open**: there is still no React Testing Library, so no test
asserts rendered DOM, computed heading order, or actual announcement. These tests
prevent silent regression of the fixes; they do not prove screen-reader
behaviour.

---

## 10. Clean-database validation (State A)

A fresh database (`atlas_state_a`) was created, migrated from empty, seeded, and
exercised.

| Step | Result |
| --- | --- |
| `alembic upgrade head` from an empty database | PASS — `0001_stage1_baseline` → `0002_stage2_research_foundation` |
| `alembic current` | `0002_stage2_research_foundation (head)` |
| `alembic heads` | `0002_stage2_research_foundation (head)` — single head |
| Seed fixture instruments | PASS — 7 instruments |
| Full backend suite | **386 passed, 0 failed** |
| J1–J9 journeys + Stage 12 acceptance | **70 passed** |
| Stage 11 security regression | **33 passed** |

---

## 11. Non-empty-database validation (State B)

A second database (`atlas_state_b`) was migrated and then populated via
`backend/scripts/populate_state_b.py` with **committed** rows owned by accounts
no test knows about — deliberately including the shapes that broke the suite:

- 3 unrelated users, each with a holding, a watchlist entry and a private note;
- 3 READY research artifacts, each with linked Evidence (ordered per NFR-13);
- **3 PENDING `research.generate` jobs** — the exact residue that previously
  caused 8 failures.

| Step | Result |
| --- | --- |
| Full backend suite | **386 passed, 0 failed** — identical count and identical assertions to State A |
| J1–J9 journeys + Stage 12 acceptance | **70 passed** |
| Stage 11 security regression | **33 passed** |
| Unrelated data intact afterwards | PASS — still 3 users, 3 PENDING jobs, 6 artifacts, 3 Evidence rows. The suite neither depended on nor damaged them. |

The same behavioural assertions pass in both environments, and no assertion
depends on a global row count.

---

## 12. Residual risks

Carried forward from Stage 12 §17 unless stated otherwise.

1. **Fixture-shaped confidence (highest, unchanged).** Every data-dependent PASS
   was produced against fixture providers. The honesty machinery is proven; the
   data is not real. R5/R6 stay live until a vendor exists (D3 closed freshness
   only) and until the SEC corpus lands.
2. **D-05 is now enforced but still unexercised by real data.** The invariant is
   proven by synthetic future-dated and malformed inputs. The first real SEC
   filing will be the first production test of it, and the fixture corpus still
   uses one frozen `_AS_OF` constant. **Reduced from a gap to a residual risk.**
3. **`captured_at` remains Atlas's own clock.** The invariant relates a source's
   publication time to Atlas's capture time. It cannot detect a source that
   *lies* about its publication date — only one that claims the future. Detecting
   mis-dated sources requires corroboration the system does not have in v0.1.
4. **Evidence integrity is detective, not preventive** (unchanged). The hash is
   stored but not re-verified on read.
5. **Accessibility is not certified** (unchanged, narrowed). Static analysis and
   source-scan tests only; no screen-reader pass, no automated axe run, no
   rendered-DOM tests (**D-15**).
6. **Instrument-page heading styling** — `<h2>` elements for Research and Notes
   are styled with the page-title class. Heading *levels* are semantically
   correct (h1 → h2 → h3); only the visual weight diverges. Fixing it means
   restyling, which the brief excludes as redesign. **Documented, not PASS.**
7. **`window.confirm` for note deletion** (D-09 #7) — inconsistent with the
   app's in-page error patterns. It is natively accessible and keyboard-operable,
   so it is not an accessibility defect; replacing it with an in-page confirm
   dialog is a UI change requiring focus-trap work. **Out of v0.1 scope,
   documented, not silently marked PASS.**
8. **Full responsive design pass** — breakpoints added here prevent overflow on
   narrow viewports; the 10-column holdings table still relies on horizontal
   scroll (now keyboard-reachable and named). A genuine mobile layout for that
   table is a design decision. **Out of v0.1 scope.**
9. **In-process rate limiting** (D-14, unchanged) — per-replica, materially
   weaker under multi-replica deployment. Relevant at Stage 13.
10. **Retention undefined (D10, unchanged)** and **D-11** — user deletion
    `SET NULL`s artifacts and orphans Evidence. Stage 12.1 works *around* D-11 in
    the cleanup script's deletion order; it does not fix the schema.
11. **Test isolation still rests on transaction rollback.** There is no
    per-worker database and no truncation, so the suite remains serial;
    `pytest-xdist` would need per-worker databases first.
12. **Live browser re-verification was not completed this pass.** The browser
    automation tool failed with a tab-routing fault. Framing was confirmed on the
    unauthenticated and authenticated home screens before the failure; the
    remaining screens are covered by the automated journey suites, the frontend
    source-scan tests, and a successful production build. A manual browser pass
    is recommended before Stage 13.

---

## 13. Unresolved product decisions

Unchanged by this pass. Stage 12.1 closed **no** product decision.

| ID | Status |
| --- | --- |
| D3 | CLOSED (delayed data) — **vendor still unselected** |
| D4 | CLOSED (US common stocks + ETFs, subject to vendor coverage) |
| D7 | CLOSED (structured data + SEC filings, no news) — **the D-05 precondition is now satisfied; ingestion itself is not built** |
| D14 | CLOSED (informational research tool, not investment advice) |
| **D5, D6, D8, D9, D10, D11, D12, D16, D17, D18** | **OPEN — not touched, not inferred, not closed** |

Consequences that remain in force: no cash holding, no benchmark, no alerting,
`AUTH_MODE=password` fallback, no retention policy, no Market Context, and
private notes never sent to any provider.

---

## 14. Validation results

All commands run from the repository root against Postgres 16 via Compose.

**Backend**

| Check | Command | Result |
| --- | --- | --- |
| Tests | `make test` | **386 passed** |
| Lint | `ruff check atlas tests` | All checks passed |
| Format | `ruff format --check atlas tests` | 173 files already formatted |
| Types | `mypy atlas` | Success — no issues in 135 source files |

**Frontend**

| Check | Command | Result |
| --- | --- | --- |
| ESLint | `make web-lint` | No warnings or errors |
| TypeScript | `make web-typecheck` | Clean (`tsc --noEmit`) |
| Unit tests | `make web-test` | **60 passed** (was 46; +14 accessibility) |
| Production build | `make web-build` | Compiled successfully; 10 routes generated |

**Database / infrastructure**

| Check | Result |
| --- | --- |
| `alembic current` | `0002_stage2_research_foundation (head)` |
| `alembic heads` | single head |
| Clean migration from empty database | PASS (State A) |
| `docker compose config` | valid |
| `make skeleton-check` | Backend and web validation checks passed |

---

## 15. Verdict

Stage 12.1 is **complete**. **No P0 or P1 defect remains.**

- **NFR-13** moves from **PARTIAL to PASS**: the invariant is now enforced
  deterministically at the Evidence boundary and proven by 21 tests. Residual
  risk 2 above is a data-availability caveat, not an unenforced requirement.
- **NFR-11** remains **PARTIAL** honestly. Six of nine D-09 findings are fixed
  and one partially; three items (§12 items 6–8) are documented as out of v0.1
  scope rather than rounded up to PASS.
- **D-03** (test hermeticity) and **D-12** (route boundaries) are closed. **D-05**
  is closed. **D-09** is reduced but not closed. **D-11, D-13, D-14, D-15** remain
  open.

**Stage 13 (Railway deployment) is not started and is not authorised by this
document.** The engineering preconditions Stage 12 attached to it are now met;
the remaining gates (vendor selection under D3, and D9/D17) are product
decisions.
