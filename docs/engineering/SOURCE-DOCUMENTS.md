# Source Documents

**Status:** Implemented (identity and provenance boundary only). No product
decision closed.
**Date:** 2026-09-11
**Related:** D7, NFR-13 / D-05, `docs/engineering/ISSUER-IDENTITY.md`,
`docs/engineering/EVIDENCE-DATABASE-INVARIANTS.md`,
`docs/engineering/SEC-STRUCTURED-DATA-FOUNDATION-ASSESSMENT.md` §B2 / step 4
(source-document subset — metadata only; raw retention deferred).

This document describes Atlas-owned source-document identity and its optional
relationship to Evidence. It does **not** authorise SEC/EDGAR network access,
credentials, ingestion workers, raw filing storage, parsed sections,
`fundamental_facts`, Stage 13 market-data providers, or a public
source-document HTTP API.

---

## Atlas document identity

Canonical document identity is an **Atlas UUID** (`research.source_documents.id`).

Do **not** use any of the following as the Atlas document primary key:

- URL
- issuer name
- ticker / symbol
- Atlas instrument UUID
- filename
- accession number alone (without a source system)

External document identifiers remain external identifiers.

Migration: `0005_source_documents` (revises `0004_issuer_identity`).

---

## External identifiers

External document identity is modelled as a **source-scoped natural key**:

| Column | Rule |
| --- | --- |
| `source_system` | Closed vocabulary CHECK; v0.1 value: `SEC_EDGAR` |
| `external_document_id` | Opaque non-blank string (e.g. an SEC accession number) |

Uniqueness:

- `(source_system, external_document_id)` — one external document id maps to at
  most one Atlas source document **within that source system**

This deliberately does **not** assume accession numbers are globally unique
across every possible source system. Extending the `source_system` vocabulary
(e.g. other regulators or company-document stores) requires an explicit
migration that widens the CHECK.

`document_type` records the form/type **verbatim as stated by the source**
(e.g. `10-K`, `10-Q`, `10-K/A`). It is non-blank free text — not a closed
product enum in this migration.

Optional `amendment_of_external_id` may store an opaque sibling external id
when the source distinguishes an amendment or variant. It is metadata only;
self-FK amendment lineage is future work.

---

## Issuer relationship

| Column | Rule |
| --- | --- |
| `issuer_id` | FK → `instruments.issuers.id` (`ON DELETE RESTRICT`) |

Documents attach to the **Atlas issuer UUID**, never to a ticker. One issuer may
have many source documents. Deleting an issuer that still has documents is
restricted so corpus history is not silently dropped.

Instrument-scoped surfacing remains a later concern and must go through
**CONFIRMED** issuer↔instrument links (`docs/engineering/ISSUER-IDENTITY.md`).

---

## Provenance

| Field | Meaning |
| --- | --- |
| `issuer_id` | Atlas issuer the document belongs to |
| `source_system` | Which external system minted the document id |
| `external_document_id` | That system's document id |
| `document_type` | Form/type as stated by the source |
| `source_url` | Optional public locator (not identity) |
| `source_published_at` | Filed/published instant from the source, or `NULL` |
| `captured_at` | When Atlas recorded the document row |
| `amendment_of_external_id` | Optional opaque amendment/variant hint |
| `created_at` / `updated_at` | Row timestamps |

Missing values stay missing. Atlas must **not** invent publication timestamps,
URLs, form types, or amendment links.

---

## Temporal semantics

NFR-13 remains in force for source documents:

```
source_published_at <= captured_at
```

whenever `source_published_at` is known. Equality is permitted. Missing
publication remains allowed and must stay `NULL`; `captured_at` is never
substituted.

| Concern | Enforced where |
| --- | --- |
| Ordering when both timestamps are present | Application (`validate_source_timestamps` in the document repository) **and** DB CHECK |
| Missing `source_published_at` | Application permits; DB CHECK permits |
| Naive / non-datetime / `date`-only values | Application only (same Evidence temporal validator) |

The Evidence temporal validator is **not** weakened. Document creation reuses
it as the same NFR-13 choke point.

---

## Evidence relationship

`evidence.evidence.source_document_id` is a **nullable** FK →
`research.source_documents.id` (`ON DELETE RESTRICT`).

Rules:

1. Existing Evidence rows remain valid with `source_document_id = NULL`.
2. Evidence is **not** required to reference a source document yet.
3. `source_url` on Evidence is **retained** and is still not document identity.
4. When `source_document_id` is set, FK integrity is mandatory — partial /
   dangling references are rejected.
5. Deleting a source document that Evidence still references is restricted.
6. No `section_ref` column is added in this migration; parsed section locators
   are a later task (D7 locator half).

Ingestion must not write Evidence. Corpus rows are shared reference data;
Evidence remains claim rows owned transitively through research artifacts.

No public source-document API is exposed. The Evidence HTTP responses are
unchanged and do not yet surface `source_document_id`.

---

## Future SEC integration boundary

When SEC filings ingestion is separately authorised:

1. Resolve filing issuer → Atlas issuer via `issuer_identifiers` (`SEC_CIK`).
2. Insert `source_documents` with `source_system = SEC_EDGAR` and the accession
   number as `external_document_id`.
3. Retain raw bytes elsewhere and link them later (not in this migration).
4. Parse sections deterministically with a `parser_version`.
5. Research may then cite `(source_document_id, section_ref)` on Evidence.

Out of scope here (and not implemented):

- SEC/EDGAR HTTP client or downloads
- credentials / User-Agent configuration
- ingestion workers / job classes
- raw object storage / digests
- `source_document_sections`
- `fundamental_facts`
- public corpus browsing API

---

## Raw retention (future work)

Raw filing retention is a **separate boundary**. This migration establishes
metadata/provenance identity only.

A future raw store should be:

- immutable and content-addressed
- referenced by an opaque key from `source_documents` (not a filesystem path)
- independent of Postgres `bytea` / large objects for v0.1-sized filings

No `raw_object_key` / `raw_digest` columns are added until that store is
authorised, so the schema does not imply storage that does not exist.

---

## Parsed sections (future work)

D7 requires a locator of document id **plus** section/page. This migration
supplies only the document-id half via Atlas `source_documents.id`.

Parsed sections (`section_ref`, `parser_version`, deterministic extraction,
no LLM) remain future work and must not mutate raw retention.

---

## Ownership / security

Source-document tables have **no `user_id`**. They are shared corpus identity
for future research, not user-owned resources. Do not expose them through
user-scoped Evidence endpoints without a separate authorisation design.

---

## Known limitations

1. `source_system` vocabulary is intentionally narrow (`SEC_EDGAR` only).
2. `document_type` is unconstrained free text beyond non-blank.
3. No raw retention columns or object store.
4. No parsed section table; Evidence has no `section_ref` yet.
5. Amendment lineage is opaque external-id metadata only (no self-FK).
6. No filing period columns (`period_start` / `period_end`).
7. No public API; repository port is internal infrastructure.
8. URL validity is not strengthened beyond non-blank when present (same stance
   as Evidence).
9. Application still owns timezone-aware datetime validation; the DB CHECK
   only orders stored `timestamptz` instants.
