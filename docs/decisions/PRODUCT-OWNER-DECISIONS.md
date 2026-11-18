# Product-Owner Decision Register (PRD §7 open items)

**Purpose:** Authoritative, append-only record of Product-Owner resolutions to the
open decisions enumerated in `docs/product/PRD-v0.1.md` §7 (D1–D18).

**Relationship to other documents**

- `docs/product/PRD-v0.1.md` is the historical acceptance authority and is **not**
  edited when a decision closes. Its §7 table records the *question*; this register
  records the *answer* and its date.
- Where this register and the Technical Specification / System Architecture
  conflict, this register wins (Tech Spec §0 authority order: PRD PODs and ADR-001
  override the Tech Spec; a closed PRD §7 item carries the same authority).
- ADR-001 remains unchanged; these are product-scope decisions, not architecture
  changes.

**Status vocabulary:** `CLOSED` (decided, binding) · `OPEN` (not decided; must not
be invented by implementers).

---

## Register

| ID | Question (PRD §7) | Status | Decided | Resolution |
| --- | --- | --- | --- | --- |
| D3 | Market-data vendor and delayed vs EOD vs real-time | **CLOSED** (freshness) · vendor **PROVISIONAL** | 2026-08-28 | Option **B** — **15-minute delayed** data. Preferred vendor **Massive**, **PROVISIONAL / PENDING COMMERCIAL CONFIRMATION**. Alpaca is **withdrawn** as a preferred/user-facing provider. Final vendor selection is **not** closed. |
| D4 | Instrument universe cutoff | **CLOSED** | 2026-08-28 | Option **B** — all major-exchange US common stocks and ETFs, subject to vendor coverage/licensing. |
| D7 | AI corpus for v0.1 | **CLOSED** | 2026-08-28 | Option **B** — structured market/fundamental data **plus SEC filings**. No news. |
| D14 | Name and legal framing of the product | **CLOSED** | 2026-08-28 | Option **A** — informational research tool, not investment advice. |
| D18 | Canonical instrument identifier strategy for later options/crypto | **CLOSED** | 2026-08-28 | Internal **UUID** is canonical identity; identity metadata is type + venue (where applicable) + symbol; provider identifiers are **separate mappings**; model extensible to options/crypto, but v0.1 user-facing support stays **EQUITY and ETF only**. |
| D5 | Whether cash is a first-class holding | OPEN | — | Not decided. Book remains equity/ETF-only. |
| D6 | Cost basis required vs optional; average cost vs lots | OPEN | — | Not decided. Optional average cost remains a proposal only. |
| D8 | Whether v0.1 includes any alerting | OPEN | — | Not decided. No alerting exists. |
| D9 | Auth identity provider | OPEN | — | Not decided. Implementation remains on the Tech Spec deferred fallback (`AUTH_MODE=password`). |
| D10 | Retention of Evidence and research artifacts | OPEN | — | Not decided. NFR-6 default proposal still in force. |
| D11 | Benchmark for portfolio snapshot | OPEN | — | Not decided. No benchmark shown. |
| D12 | Geographic eligibility | OPEN | — | Not decided. |
| D16 | Market Context contents and first shipping stage | OPEN | — | Not decided. No Market Context in v0.1. |
| D17 | Whether holdings/notes may be sent to a third-party LLM | OPEN | — | Not decided. Private notes are still never sent to any provider. |

The OPEN rows are listed explicitly so that closing D3/D4/D7/D14/D18 cannot be read
as closing anything else. D13 is tracked in PRD §18 and is not restated here.

---

## D14 — Legal framing of the product

**Decision (2026-08-28): Option A.** Atlas v0.1 is an **informational research
tool**. It is **not** investment advice and must not be framed as advice,
decision support, or a managed/brokerage product.

**Binding consequences**

1. Product copy states, persistently and per session, that Atlas is
   informational, is not investment advice, and does not claim certainty about
   future market movements (FR-4).
2. Per PRD AC-3, that framing must be reachable **without a footer-only maze** —
   it must be seen at least once per session by a user who reads the research
   pane. Footer placement alone is insufficient.
3. Framing copy is no longer "provisional": copy that hedges by citing D14 as
   unresolved must be removed.
4. The words "decision support" must not be used as v0.1 product framing. (The
   term may still appear in roadmap/architecture documents describing the
   post-v0.1 direction.)

**Does not decide:** the product *name*, marketing positioning, or any
jurisdiction-specific regulatory disclosure text. Those remain product-owner
work and are out of scope for v0.1 engineering.

---

## D3 — Market-data freshness

**Decision (2026-08-28): Option B.** v0.1 uses **delayed** market data.

**Binding consequences**

1. Delayed (or end-of-day) data must **never** be presented as live, real-time,
   streaming, or current-price (FR-11, AC-9). Cadence and as-of must be shown
   wherever a price is shown.
2. **No vendor is selected.** Vendor selection remains an open
   implementation/vendor-evaluation task, gated on cost, coverage,
   redistribution terms and licensing. Implementers must not name, hard-code, or
   assume a vendor; the `MarketDataProvider` port stays vendor-agnostic.
3. Fixture/fake providers remain development infrastructure and must continue to
   be labelled as non-production data.

**Explicitly not decided:** vendor identity, contract, refresh cadence in
minutes, and redistribution posture.

### D3 update (2026-08-28, post vendor evaluation)

Supersedes consequence 2 above and the "refresh cadence" carve-out. See
`docs/engineering/MARKET-DATA-VENDOR-EVALUATION.md`.

**Final D3 state**

| Aspect | State |
| --- | --- |
| Freshness | **DECIDED / CLOSED** — 15-minute delayed market data |
| Vendor | **PREFERRED / PROVISIONAL** — Alpaca Market Data API |
| Feed | Delayed **SIP** (US SIP / all-US-exchange consolidated feed) |
| Commercial & display entitlement | **STILL REQUIRES CONFIRMATION** — blocking |

**Binding consequences (updated)**

1. Cadence is now decided: **15-minute delayed**. It must be labelled honestly
   wherever a price is shown and must never be presented as live or real-time.
2. **Alpaca is preferred, not selected.** Selection is **PROVISIONAL** until
   commercial/display licensing for Atlas is **explicitly confirmed**.
3. **A personal/individual Alpaca subscription must not be assumed to permit
   user-facing Atlas display or any redistribution.** Individual entitlements
   generally cover the subscriber's own use only.
4. **No production Alpaca integration may be implemented** until the
   licensing/entitlement question is confirmed. No adapter, no credentials, no
   configuration surface implying one exists.
5. The `MarketDataProvider` port stays vendor-agnostic and unchanged;
   `FixtureMarketDataProvider` remains the default development provider,
   labelled non-production.
6. If approved, Alpaca is implemented **only as an adapter behind the existing
   provider port** — never referenced from domain, application or API layers.

**Still not decided:** contract terms, cost, attribution/caching/retention
constraints, and whether the display entitlement is obtainable at all. Also
unchanged: the alternatives evaluated (Massive, Twelve Data, Tiingo) are
**not** selected and remain fallbacks only.

**Does not decide anything else.** D5, D6, D8, D9, D10, D11, D12, D16, D17 and
D18 remain **OPEN**.

### D3 update (2026-08-28, post redistribution/licensing review) — supersedes the vendor half of the entry above

This entry is **additive**. The preceding D3 entries remain as the historical record
and are not rewritten. Where they conflict with this entry on **vendor identity**,
this entry wins. The **freshness decision is unchanged**.

**Authoritative D3 state**

| Aspect | State |
| --- | --- |
| Freshness | **CLOSED — 15-minute delayed market data** (unchanged) |
| Universe (D4) | **CLOSED** — all major-exchange US common stocks and ETFs (unchanged) |
| Preferred vendor | **Massive** |
| Vendor status | **PROVISIONAL / PENDING COMMERCIAL CONFIRMATION** |
| Alpaca | **Withdrawn** as preferred/user-facing provider |
| Final vendor selection | **NOT closed** |

**Required entitlement.** A vendor is only viable if **all three** hold together:

1. customer-facing display / redistribution rights,
2. broad/full US market coverage,
3. 15-minute delayed data.

Any one of the three alone is insufficient.

**Binding consequences**

1. Freshness remains **15-minute delayed**, labelled honestly wherever a price is
   shown, and never presented as live, real-time or streaming.
2. **Alpaca is withdrawn** as the preferred/user-facing provider following the
   redistribution/licensing review. It must not be named as the intended vendor.
3. **Massive is preferred provisionally only**, pending commercial confirmation of
   the three-part entitlement above. Preference is not selection.
4. **No subscription has been purchased or assumed** with any vendor, and no
   personal/individual entitlement may be assumed to permit user-facing Atlas
   display or any redistribution.
5. **No production integration is authorised** — no provider adapter, no
   credentials, no migration, no configuration surface implying a vendor exists.
6. The `MarketDataProvider` port stays vendor-agnostic;
   `FixtureMarketDataProvider` remains the default development provider, labelled
   non-production.
7. The **product decision (delayed data) and procurement/vendor selection remain
   distinct.** Closing freshness does not close vendor choice, and a change of
   vendor does not reopen freshness.

**Still not decided:** final vendor identity, contract terms, cost,
attribution/caching/retention constraints, and whether the required display
entitlement is obtainable from Massive or any other vendor.

**Does not decide anything else.** D5, D6, D8, D9, D10, D11, D12, D16 and D17
remain **OPEN**.

---

## D4 — Instrument universe

**Decision (2026-08-28): Option B.** v0.1 supports **all major-exchange US
common stocks and ETFs**.

**Binding consequences**

1. The supported universe is not narrowed to an index subset.
2. Actual coverage is **subject to the coverage and licensing of the eventually
   selected vendor (D3)**. Coverage holes must degrade honestly
   (`NOT_IN_UNIVERSE` / missing-quote states), never fabricate instrument
   identity or price.
3. Out of scope, unchanged: OTC, delisted, options, crypto (D18 open).
4. Universe membership stays a configurable source behind the instruments
   module; the current 7-symbol fixture universe remains an engineering fixture,
   not the product universe.

---

## D7 — AI research corpus

**Decision (2026-08-28): Option B.** The v0.1 research corpus is **structured
market/fundamental data plus SEC filings**.

**Binding consequences**

1. **News is excluded.** Adding any news source requires a separate, explicit
   product-owner approval recorded in this register.
2. v0.1 research remains sourced summarisation producing first-class Evidence
   with provenance (FR-23–FR-25). No Predictions or Decisions.
3. SEC filing ingestion must record source identity, locator (document id +
   section) and `source_published_at`, and must respect NFR-13 (no look-ahead).
   Defect D-05 in `docs/engineering/STAGE-12-ACCEPTANCE-TESTING.md`
   (`source_published_at` is unvalidated) **must be closed before a real filings
   corpus is ingested**.
4. D17 (LLM data-handling rules) remains **open**; a production LLM adapter is
   still gated on it. Private notes continue to be excluded from any provider
   payload.

**Engineering assessment.** The architecture assessment for the SEC / structured
research-data foundation is complete and recorded in
`docs/engineering/SEC-STRUCTURED-DATA-FOUNDATION-ASSESSMENT.md` (initial
2026-08-28; re-verified 2026-09-11). It recommends two distinct source
boundaries (filings vs fundamentals), Atlas-owned document/issuer surrogates
with accession/CIK as source-scoped natural keys only, explicit
issuer↔instrument links that never treat ticker as identity, append-only
fundamental facts keyed with the source publication instant, and queue
hardening before unattended ingestion. D-05 / NFR-13 remains closed and must
stay enforced. **Ingestion itself is not built and is not authorised by this
assessment.** Migration `0003`, ports, raw storage and any real SEC client remain
recommendations only.

---

## D18 — Canonical instrument identifier strategy

**Decision (2026-08-28): CLOSED.**

> Atlas uses an internal UUID as the canonical instrument identity. Instrument
> identity metadata includes instrument type, venue where applicable, and symbol.
> Provider-specific identifiers are separate mappings and must not replace the
> Atlas UUID. The model remains extensible to options, crypto and future
> instrument classes, while v0.1 user-facing support remains limited to EQUITY
> and ETF.

**Binding consequences**

1. The internal UUID (`instruments.instruments.id`) is the **only** canonical
   instrument identity. Every reference to an instrument — in tables, job
   payloads, and internal APIs — resolves to that UUID.
2. **No provider, vendor or exchange identifier may ever become the primary key,
   a foreign key, or a substitute for the Atlas UUID.** Provider identifiers are
   held as separate mappings.
3. Instrument identity metadata is **instrument type + venue (where applicable) +
   symbol**. Venue is nullable because it does not apply to every class; a
   missing venue must be left absent and **must never be fabricated or guessed**,
   on the same honesty principle that governs prices.
4. `instrument_type` remains an **open** column and **must not** be narrowed to a
   closed database enum. The existing schema test guarding this is a D18
   requirement, not an incidental test.
5. **Extensibility is structural only.** Options and crypto remain **out of v0.1
   scope and are not implemented.** v0.1 user-facing instrument support stays
   **EQUITY and ETF**, enforced in the application layer. A schema capable of
   representing a future class does not authorise exposing it.
6. Ticker/symbol remains a human-facing lookup key, **not** identity. Symbol
   uniqueness must not be treated as a permanent multi-asset identifier strategy.

**Engineering assessment.** The schema-impact assessment is complete and recorded
in `docs/engineering/D18-SCHEMA-IMPACT.md`. It found that the Stage 2 schema
already satisfies the load-bearing half of D18 — surrogate UUID primary key, all
seven referencing foreign keys on that UUID, no denormalised `symbol` column, no
vendor identifier used as a key, and an open `TEXT` instrument type — so **no
foreign-key change, no data migration and no identity rewrite is required.** The
remaining gaps are additive: symbol-only uniqueness, venue not modelled as
identity, and no provider mapping.

**Not yet implemented, and not authorised by this closure.** Migration `0003`,
the `venue_mic` column, the revised uniqueness constraints and the
`instrument_provider_identifiers` mapping table are **recommendations only**. No
production code, model, seed, test or migration has been changed. Implementation
requires separate authorisation.

**Known open gap, deliberately preserved.** Symbol is still the repository upsert
key, so a **ticker rename would create a second instrument and split a user's
holdings across two rows**. D18 does **not** resolve this, and closing D18 must
not be read as having fixed it. Whether Atlas needs symbol history, an instrument
merge capability, or neither, remains undecided — and instrument merge carries
unresolved Evidence-provenance consequences, since re-pointing identity would
silently re-attribute historical Evidence. See §9, R7 and §20 of the assessment.

**Explicitly not decided by D18:** the venue vocabulary authority (ISO 10383 MIC
is recommended but unconfirmed against any vendor); whether the v0.1 symbol
uniqueness rule should exclude inactive instruments, which governs whether a
delisted ticker may be reused; the provider-key vocabulary (naming providers
remains gated on D3); corporate-action and ticker-rename handling; non-USD
currency support; and the sequencing of the migration relative to Stage 13 and
the outstanding Alpaca display-entitlement question.

**Does not decide anything else.** D5, D6, D8, D9, D10, D11, D12, D16 and D17
remain **OPEN**. D3 remains freshness-CLOSED with a **provisional** vendor, and
D18 neither selects a provider nor authorises a production adapter.

---

## Change history

| Date | Change |
| --- | --- |
| 2026-09-11 | **D7 engineering assessment recorded (decision unchanged).** Architecture assessment for the SEC / structured research-data foundation completed and re-verified in `docs/engineering/SEC-STRUCTURED-DATA-FOUNDATION-ASSESSMENT.md`. D7 remains CLOSED as structured market/fundamental data + SEC filings, no news. **No ingestion implemented, no SEC endpoint contacted, no migration created, no product decision closed or reopened.** Stage 13 not started. D5, D6, D8, D10, D11, D12, D16, D17 remain OPEN. |
| 2026-08-28 | Register created. D14=A, D3=B, D4=B, D7=B recorded as CLOSED. All other PRD §7 items explicitly left OPEN. |
| 2026-08-28 | **D18 CLOSED.** Internal UUID confirmed as canonical instrument identity; identity metadata is type + venue (where applicable) + symbol; provider identifiers are separate mappings that must not replace the UUID; model stays extensible to options/crypto while v0.1 user-facing support remains **EQUITY and ETF only**. Schema-impact assessment recorded in `docs/engineering/D18-SCHEMA-IMPACT.md`. **No code, model, seed, test or migration changed; migration `0003` and the provider mapping are recommendations only and are not authorised by this closure.** The ticker-rename gap (symbol is still the upsert key; a rename would split a user's holdings) is **explicitly preserved as unresolved**. D5, D6, D8, D9, D10, D11, D12, D16 and D17 remain OPEN. |
| 2026-08-28 | D3 vendor evaluation completed. Freshness narrowed to **15-minute delayed** (CLOSED). **Alpaca Market Data API, delayed SIP** recorded as **preferred/PROVISIONAL**, gated on explicit commercial/display licensing confirmation; no production integration authorised. See `docs/engineering/MARKET-DATA-VENDOR-EVALUATION.md`. D5, D6, D8, D9, D10, D11, D12, D16, D17, D18 remain OPEN. |
| 2026-08-28 | **D3 vendor recommendation changed after the redistribution/licensing review.** The technical vendor recommendation moves from **Alpaca** to **Massive**. **Alpaca is withdrawn as a preferred/user-facing provider.** **Massive is preferred provisionally, pending commercial confirmation** of the required entitlement — customer-facing display/redistribution rights **and** broad/full US market coverage **and** 15-minute delayed data, all three together. **The D3 freshness decision is unchanged (CLOSED — 15-minute delayed)** and D4 remains CLOSED; this change affects **procurement/vendor selection only**, which stays distinct from the product decision. Final vendor selection is **not** closed, **no subscription has been purchased or assumed**, and **no production integration is authorised**. Additive entry only — prior D3 entries are preserved unedited. |
