# Evidence Database Invariants

**Status:** Implemented (persistence integrity only). No product decision closed.
**Date:** 2026-09-11
**Related:** NFR-13 / D-05, `docs/engineering/STAGE-12.1-ACCEPTANCE-CLEANUP.md`,
`docs/engineering/SEC-STRUCTURED-DATA-FOUNDATION-ASSESSMENT.md` §A5 / step 2
(Evidence hardening subset — CHECK constraints only).

This document describes database CHECK constraints on `evidence.evidence`.
It does **not** authorise SEC/EDGAR ingestion, Stage 13 market-data providers,
`source_documents`, issuers, fundamental facts, or new Evidence columns.

---

## Purpose

Application and domain validation remain the primary Evidence gates. Database
CHECKs are defence in depth so a future writer that bypasses
`SqlAlchemyEvidenceRepository.create` still cannot persist rows that violate
simple, PostgreSQL-expressible integrity rules.

---

## Constraints added

Migration: `0003_evidence_database_checks`
(revises `0002_stage2_research_foundation`).

| Constraint | Expression | Why |
| --- | --- | --- |
| `ck_evidence_horizon_vocabulary` | `horizon IS NULL OR horizon IN ('SHORT', 'MEDIUM', 'LONG')` | Already present since migration `0002`. Unchanged by `0003`. (Some databases created via Alembic naming convention may store this as `ck_evidence_ck_evidence_horizon_vocabulary`.) |
| `ck_evidence_source_not_blank` | `char_length(btrim(source, E' \t\n\r')) > 0` | Core provenance identifier must be present and non-whitespace. |
| `ck_evidence_source_type_not_blank` | `char_length(btrim(source_type, E' \t\n\r')) > 0` | Core provenance classifier must be present and non-whitespace. |
| `ck_evidence_claim_excerpt_not_blank` | `char_length(btrim(claim_excerpt, E' \t\n\r')) > 0` | Evidence content must not be empty/whitespace-only. |
| `ck_evidence_source_url_not_blank` | `source_url IS NULL OR char_length(btrim(source_url, E' \t\n\r')) > 0` | When a locator is stored, it must not be blank. `NULL` remains the missing-locator state. |
| `ck_evidence_source_published_at_not_after_capture` | `source_published_at IS NULL OR source_published_at <= captured_at` | NFR-13 ordering at the storage layer when both timestamps are present. Missing publication stays `NULL` (never backfilled). |

All five new constraints are additive CHECK constraints on the existing table.
No columns, indexes, foreign keys, or tables were added.

Alembic `name` arguments in migration `0003` are short tokens
(`source_not_blank`, …). The project naming convention expands them to
`ck_evidence_<token>` in PostgreSQL.

SQLAlchemy model: `backend/atlas/infrastructure/persistence/models/evidence.py`
mirrors the same expressions so metadata stays aligned with the migrated schema.

---

## Temporal validation boundary

**Authoritative rule (NFR-13 / D-05):**

```
source_published_at <= captured_at
```

whenever `source_published_at` is known. Equality is permitted. Missing
publication is permitted and must remain `NULL`; `captured_at` is never
substituted.

| Concern | Enforced where |
| --- | --- |
| Ordering when both timestamps are present | Application (`temporal.py` + repository choke point + pipeline set gate) **and** DB CHECK |
| Missing `source_published_at` (`NULL`) | Application permits; DB CHECK permits |
| Naive / non-datetime / `date`-only values | **Application only** — rejected before insert |
| Timezone-aware comparison semantics | **Application only** — values are compared after `astimezone(UTC)` |
| Inventing or backfilling publication timestamps | Forbidden everywhere; not represented as a CHECK |

PostgreSQL `timestamptz` stores an absolute instant. The DB CHECK therefore
enforces ordering of stored instants. It does **not** encode Python-level
timezone-awareness validation, type parsing, or provider-specific semantics.
Those remain application/domain responsibilities.

---

## What remains application-level

Do **not** treat the following as guaranteed by these CHECKs:

- `source_type` vocabulary (`STRUCTURED_FIELD`, `SEC_FILING`, …) — still open
  `TEXT`; vocabulary CHECK deferred until the set is authorised
- URL scheme / host / format validation for `source_url`
- `integrity_hash` uniqueness or format
- Non-blank `model_version` / `prompt_version` on Evidence rows (columns remain
  nullable; artifact-level research validation is separate)
- `provenance_complete` as a persisted flag (derived at validation time)
- Claim-to-source substring / numeric grounding (`validate_research_output`)
- Prohibited-language scanning
- Visibility / ownership (`generated_artifact_id` → artifact `user_id`)
- Append-only policy (no UPDATE/DELETE on the repository port)

---

## Migration details

| Item | Value |
| --- | --- |
| Revision id | `0003_evidence_database_checks` |
| Down revision | `0002_stage2_research_foundation` |
| Head after apply | single head `0003_evidence_database_checks` |
| Scope | `evidence.evidence` CHECK constraints only |
| Downgrade | Drops the five new CHECKs; leaves `0002` horizon CHECK intact |

Existing rows must already satisfy the new CHECKs or `upgrade` fails. No
backfill SQL is included by design (timestamps are never invented).

---

## Tests

- `backend/tests/integration/test_evidence_database_checks.py` — each new CHECK
  rejects invalid rows and accepts valid ones; multi-row failure leaves no
  partial Evidence for the instrument; constraint names present in
  `pg_constraint`; repository happy-path still persists.
- Existing Evidence temporal / pipeline tests remain the authority for NFR-13
  application behaviour and “no partial Evidence on temporal reject”.

---

## Known limitations

1. Blank-field CHECKs trim space/tab/newline/carriage-return via `btrim(..., E' \t\n\r')`.
   They do not reject other Unicode space characters.
2. `source_url` CHECK is **not** URL validity — only non-blank when present.
3. No `source_type` enum/CHECK until vocabulary is explicitly authorised.
4. DB temporal CHECK cannot reject naive datetimes that never reach SQL;
   application rejection remains mandatory.
5. With `commit_lease=True`, a mid-write `IntegrityError` rolls back Evidence
   writes but can leave the job `RUNNING` until the reaper — existing queue
   behaviour, unchanged here.
6. Alembic applies the project naming convention to CHECK `name` tokens. Migration
   `0003` therefore passes short names (`source_not_blank`, …); the live PostgreSQL
   names are `ck_evidence_<token>`.
