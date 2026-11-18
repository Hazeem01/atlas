# Issuer Identity

**Status:** Implemented (identity boundary only). No product decision closed.
**Date:** 2026-09-11
**Related:** D18, `docs/engineering/SEC-STRUCTURED-DATA-FOUNDATION-ASSESSMENT.md` §B4 /
step 3, `docs/engineering/D18-SCHEMA-IMPACT.md`.

This document describes Atlas-owned issuer identity and its explicit relationship
to instruments. It does **not** authorise SEC/EDGAR network access,
`source_documents`, fundamental facts, Stage 13 market-data providers, or a
public issuer HTTP API.

---

## Atlas issuer identity

Canonical issuer identity is an **Atlas UUID** (`instruments.issuers.id`).

Do **not** use any of the following as the Atlas issuer primary key:

- ticker / symbol
- SEC CIK
- provider / vendor id
- company name

`name` on `issuers` is display metadata only. It is never identity and must not
be used as a join key for research or holdings.

Migration: `0004_issuer_identity` (revises `0003_evidence_database_checks`).

---

## External identifiers

External issuer identifiers live in `instruments.issuer_identifiers`.

| Column | Rule |
| --- | --- |
| `issuer_id` | FK → `issuers.id` (`ON DELETE CASCADE`) |
| `id_system` | Closed vocabulary CHECK; v0.1 value: `SEC_CIK` |
| `id_value` | Opaque non-blank string (CIK stored zero-padded as text, **not** an integer) |

Uniqueness:

- `(id_system, id_value)` — one external id maps to at most one Atlas issuer
- `(issuer_id, id_system)` — one issuer has at most one identifier per system

SEC CIK is a **source-scoped natural key**, never an Atlas FK target and never a
column on `instruments.instruments`.

Extending the vocabulary (e.g. LEI) requires an explicit migration that widens
the CHECK; application code must not invent systems.

---

## Issuer ↔ instrument relationship

Links live in `instruments.issuer_instrument_links`.

| Column | Rule |
| --- | --- |
| `(issuer_id, instrument_id)` | Composite PK — duplicate links forbidden |
| `issuer_id` | FK → `issuers.id` (`ON DELETE CASCADE`) |
| `instrument_id` | FK → `instruments.id` (`ON DELETE RESTRICT`) |
| `confirmation_state` | `PENDING` or `CONFIRMED` (CHECK) |

The relationship is **explicit and confirmable**. Atlas must **not** create or
confirm links by ticker/name string matching. A future matcher may at most
propose `PENDING` rows via an authorised path; silent promotion is forbidden.

Supported shapes:

- one issuer → many instruments (share classes, multiple listings)
- instrument ticker changes without changing issuer identity (instrument UUID
  remains canonical per D18; the link stays on the UUID)
- an instrument may later change issuer over time — temporality
  (`effective_from`) is **not** modelled in this migration

---

## Confirmation semantics

| State | Meaning |
| --- | --- |
| `PENDING` | Explicit, unconfirmed candidate. **Not** an authoritative research mapping. |
| `CONFIRMED` | Authorised mapping. Future issuer-scoped source selection may use only these. |

Rules:

1. Default for new links is `PENDING`.
2. Promotion to `CONFIRMED` requires an explicit repository action
   (`confirm_link` or create with `confirmation_state=CONFIRMED`).
3. `list_confirmed_issuers_for_instrument` and `list_links_for_issuer(...,
   confirmed_only=True)` omit `PENDING` rows.
4. Invalid confirmation values are rejected by domain validation and by a
   database CHECK.

---

## Ticker / issuer distinction

| Concept | Canonical key | Role of symbol/ticker |
| --- | --- | --- |
| Instrument (D18) | `instruments.instruments.id` (UUID) | Lookup key, not identity |
| Issuer (this doc) | `instruments.issuers.id` (UUID) | Never a ticker; name is display only |

Holdings, watchlists, notes, quotes, research artifacts, and Evidence continue
to reference **instrument UUIDs**. Issuer identity does not rewrite those FKs.

---

## Historical integrity

This migration is additive. It must not:

- rewrite existing instrument UUIDs
- rewrite holdings or watchlists
- rewrite Evidence
- change D18 symbol semantics (symbol remains a lookup key; venue stays nullable
  and must never be fabricated)

Deleting an instrument that still has an issuer link is **restricted** so
history is not silently unlinked by cascade.

---

## Future SEC integration boundary

When SEC filings ingestion is separately authorised:

1. Resolve filing issuer → Atlas issuer via `issuer_identifiers` (`SEC_CIK`).
2. Attach documents to the Atlas issuer UUID (not to ticker).
3. Surface documents into an instrument lens only through **CONFIRMED**
   issuer↔instrument links.

Out of scope here (and not implemented):

- SEC/EDGAR HTTP client or downloads
- credentials / User-Agent configuration
- ingestion workers / job classes
- `source_documents` / sections / `fundamental_facts`
- automated ticker→issuer matching
- public issuer REST API

---

## Ownership / security

Issuer tables have **no `user_id`**. They are shared reference identity for
future corpus work, not user-owned resources. There is no public issuer API in
this change; do not expose issuer rows through user-scoped Evidence endpoints.

---

## Known limitations

1. No link temporality (`effective_from` / corporate-action history).
2. No rejection state (`REJECTED`) — only `PENDING` / `CONFIRMED`.
3. Multiple `CONFIRMED` issuers for one instrument are not DB-forbidden; product
   rules for that case remain open.
4. Identifier vocabulary is intentionally narrow (`SEC_CIK` only).
5. No seed data binds fixture instruments to issuers — links must be created
   explicitly when needed.
6. Application still owns “do not infer from ticker”; the schema cannot prevent
   a future buggy caller from inserting a `PENDING` row after a string match,
   but it can prevent treating that row as confirmed without an explicit write.
