# Stage 9 — Private Ticker Notes

**Status:** Implemented (2026-08-28). Engineering note — does not close product decisions.  
**Related:** Tech Spec §12 / §14.2 `/notes`, Implementation Plan Stage 9, PRD F-12 / FR-26 / AC-22 / NFR-5.

## Scope

Authenticated private ticker notes CRUD for supported EQUITY/ETF instruments.

**In scope**

- Create / list (by instrument) / get / update / delete
- Session-derived ownership isolation
- Instrument association via `InstrumentService`
- Body validation (trim, non-empty, max length)
- Server/database authoritative timestamps
- Minimal instrument-page notes UI
- Tests

**Out of scope**

- AI note summarisation, thesis scoring, sentiment classification
- Recommendation / prediction / Decision generation from notes
- Sending notes to `ResearchProvider` / LLM (D17 fallback)
- Social/sharing, public notes, collaboration
- Alerts, portfolio optimisation, automatic entry/exit extraction
- Soft-delete

## Architecture

```
HTTP → AuthenticatedPrincipal → NotesService
        → InstrumentService (EQUITY/ETF eligibility)
        → NotesRepository → PostgreSQL (notes.notes)
```

Notes are **not** wired into Research, Evidence, Predictions, or Decisions.

## API (Tech Spec §14.2)

| Method | Route | Auth | Purpose |
| --- | --- | --- | --- |
| GET | `/api/v1/instruments/{id_or_symbol}/notes` | Yes | List owned notes for instrument |
| POST | `/api/v1/instruments/{id_or_symbol}/notes` | Yes | Create `{ "body": string }` |
| GET | `/api/v1/notes/{note_id}` | Yes | Retrieve owned note |
| PATCH | `/api/v1/notes/{note_id}` | Yes | Update body only |
| DELETE | `/api/v1/notes/{note_id}` | Yes | Hard-delete owned note |

Identity always comes from the session cookie. Client-supplied `user_id` is ignored. Instrument path accepts UUID or ticker (same convention as Stage 4–8). Ownership and instrument association are immutable on update.

**Response fields:** `id`, `instrument_id`, `symbol`, `body`, `created_at`, `updated_at` (no `user_id`).

**Errors:** `401 UNAUTHENTICATED`, `404 NOT_IN_UNIVERSE`, `404 UNSUPPORTED_INSTRUMENT`, `404 NOTE_NOT_FOUND`, `400 EMPTY_NOTE_BODY`, `400 NOTE_BODY_TOO_LONG`, `400 VALIDATION`.

Cross-user get/update/delete returns `404 NOTE_NOT_FOUND` (existence hiding).

## Privacy / ownership

1. Obtain `AuthenticatedPrincipal` from the verified session.
2. Derive `user_id` from that principal only.
3. Every repository query filters by that `user_id`.
4. Operations never succeed on another user’s note.

## Validation

| Rule | Behaviour |
| --- | --- |
| Empty / whitespace-only | Rejected (`EMPTY_NOTE_BODY` or Pydantic `VALIDATION`) |
| Surrounding whitespace | Trimmed; meaningful content preserved |
| Maximum length | **8,000** characters after trim (`MAX_NOTE_BODY_LENGTH`) — engineering limit; Tech Spec requires a limit but does not specify a number |
| Over-long | Rejected without silent truncation |
| Unsupported instrument | Rejected (`UNSUPPORTED_INSTRUMENT`) |
| Unknown instrument | Rejected (`NOT_IN_UNIVERSE`) |

Notes are not interpreted, classified, rewritten, or scanned for investment intent.

## Frontend

`/instruments/[symbol]` — private notes section below Research:

- Empty state: “No notes yet.” + Add a note
- Create: textarea + save
- List: body, human-readable timestamps, edit, delete (confirm)
- Copy frames notes as private user records — not recommendations, signals, AI analysis, predictions, or Decisions

Research and Notes coexist on the page but remain separate concepts. User notes are never shown as sourced research or Evidence.

## Database

Reuses Stage 2 table `notes.notes`:

| Column | Notes |
| --- | --- |
| `id` | UUID PK |
| `user_id` | FK → `identity.users` **ON DELETE CASCADE** |
| `instrument_id` | FK → `instruments.instruments` **ON DELETE RESTRICT** |
| `body` | TEXT |
| `created_at` / `updated_at` | timestamptz |

**No new migration.** Multiple notes per (user, instrument) are allowed (no unique constraint).

## Explicit non-AI behaviour

- Notes are never passed to `ResearchProvider`, `FixtureResearchProvider`, or any LLM path.
- `ResearchContext` has no notes field; the research pipeline does not load notes.
- Notes are not Evidence and cannot become Evidence automatically.
- No recommendation / prediction / Decision behaviour is introduced.

D17 remains open; Stage 9 implements the deferred fallback (notes not sent to third-party LLMs by default).

## Testing

| Suite | Coverage |
| --- | --- |
| `tests/unit/test_stage9_notes.py` | Body normalisation, CRUD, ownership isolation, unsupported instruments |
| `tests/integration/test_stage9_notes.py` | API auth, CRUD, filter, validation, cross-user 404, CASCADE/RESTRICT, research separation |
| `apps/web/lib/notes/helpers.test.ts` | Empty state copy, timestamps, blank/over-long helpers |

## Temporary assumptions (not product decisions)

| Assumption | Notes |
| --- | --- |
| Max body length 8,000 | Tech Spec §22 requires a limit; numeric value not in PRD/Tech Spec |
| GET `/api/v1/notes/{note_id}` | Convenience beyond Tech Spec table; ownership still enforced |
| Path `{id}` accepts symbol | Parity with instruments/research/watchlist |
| Minimal notes UI in Stage 9 | Plan DoD was API-focused; stage request included frontend |
| Hard delete only | Matches Tech Spec preference for notes |

## Open product decisions (untouched)

| ID | Status |
| --- | --- |
| **D3** | Open — market-data vendor/cadence |
| **D4** | Open — universe cutoff |
| **D5** | Open — cash |
| **D6** | Open — cost basis |
| **D7** | Open — AI corpus |
| **D8** | Open — alerts |
| **D9** | Open — authentication provider |
| **D10** | Open — Evidence retention |
| **D14** | Open — legal framing |
| **D17** | Open — third-party LLM handling of holdings/notes |
| **D18** | Open — canonical instrument identifiers |

## Deviations

| Item | Spec | Delivery | Rationale |
| --- | --- | --- | --- |
| GET single note | Not listed in §14.2 table | Implemented | Needed for retrieve path / AC parity; same ownership rules |
| `{id}` vs `{id_or_symbol}` | Spec says `{id}` | Accepts UUID or ticker | Consistent with Stage 4–8 instrument routes |
| Max body length | Unspecified numeric | 8,000 | Engineering limit documented above |
