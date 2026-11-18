# Atlas Product Requirements Document (PRD) v0.1

**Status:** Product-owner decisions recorded (2026-08-27). Remaining items in §7 are still open. Do not implement until those are closed or explicitly deferred.  
**Date:** 2026-08-27  
**Author:** Atlas Product Manager (AI assistant; not an autonomous product owner)  
**Scope of this document:** Product requirements only. No application code.  
**Related:** `AGENTS.md`, `docs/product/PRODUCT-MANAGER-BRIEF.md`, `docs/decisions/ADR-001-initial-architecture.md`

This document turns the Atlas vision into testable requirements. It is deliberately conservative about MVP scope. Features that are technically possible are not assumed to belong in v0.1.

---

## 1. Document purpose

Atlas is an AI-powered market intelligence and portfolio decision-support platform, initially focused on US equities and ETFs.

This PRD:

1. Records product-owner decisions that constrain v0.1 and later stages.
2. Identifies personas and core journeys.
3. Defines functional and non-functional requirements.
4. Sets MVP scope and explicit exclusions.
5. Provides acceptance criteria.
6. Evaluates candidate features (value, complexity, dependencies, risk, MVP recommendation).
7. Describes the future intelligence architecture so v0.1 does not force a redesign.
8. Surfaces remaining ambiguities, assumptions, unresolved decisions, and product risks.

Human approval is still required for remaining open decisions before implementation.

---

## 2. Product vision (constrained)

Atlas helps an experienced, self-directed investor **understand what they hold, what they are considering, and what the evidence currently says**, across short, medium, and long horizons.

Atlas does **not**:

- Claim certainty about future market movements.
- Replace a registered investment adviser or broker.
- Execute live trades in v0.1.
- Hide the origin of numbers, research, or model outputs.
- Emit recommendations or predictions in v0.1.

Core product principles (inherited and non-negotiable):

| Principle | Product implication |
| --- | --- |
| Evidence-driven | Every material claim is tied to an Evidence record: source, timestamp, and (where relevant) calculation method. |
| Testable | User-visible behaviour has acceptance criteria. Deterministic numbers are computed in software, not by an LLM. |
| Explainable | Users can see *why* a view or statement is shown. |
| Risk-aware | Concentration, missing data, and uncertainty are first-class, not footnotes. |
| Traceable | Any future Prediction or Decision records model version, inputs, timestamp, and cited Evidence, and must later be scored against an outcome. |
| Honest | Language about the future is probabilistic and qualified. Certainty claims are product defects. |
| Extensible | v0.1 is US equities and ETFs only, but the domain model must accept additional instrument classes (including options and crypto) and later intelligence objects without a major redesign. |

---

## 3. Problem statement

Self-directed investors assembling US equity and ETF portfolios typically stitch together quotes, filings, news, and spreadsheets. That workflow is:

- Fragmented (price in one place, thesis in another, holdings in a third).
- Easy to confuse with advice or with false precision.
- Weak on evidence, timestamps, and “what did we believe when”.
- Weak on linking a holding to a time horizon.

Atlas v0.1 should be a **research workstation with a manually maintained portfolio**, not a trading product and not a black-box recommender. It is the **Research Foundation**: portfolio book, instrument research, and Evidence. Later stages add quantitative context, predictions, and decisions on top of that foundation.

---

## 4. Product-Owner Decisions

Recorded 2026-08-27. These override prior working assumptions and the original brief where they conflict. Implementation and later PRDs must not silently reverse them.

| ID | Decision |
| --- | --- |
| POD-1 | **Primary persona** is an experienced / self-directed individual investor. Advisers, institutions, day traders, and education-first beginners are out of v0.1. |
| POD-2 | **Currency** is USD. |
| POD-3 | v0.1 has **one manually maintained long-only portfolio** per user. |
| POD-4 | **Horizons** are: short = 1–20 trading days; medium = 1–6 months; long = 1+ years. |
| POD-5 | v0.1 remains **research + portfolio foundation** and **emits no recommendations and no predictions**. |
| POD-6 | **Options and crypto are out of v0.1.** The architecture **must remain extensible** for both so they can be added later without a major redesign. |
| POD-7 | **Market Context** is a first-class future intelligence concept (not implemented in v0.1). |
| POD-8 | **Evidence** is a first-class domain concept for sourced research (begins in v0.1 as the representation of sourced claims; see §20). |
| POD-9 | **Prediction** and **Decision** are first-class future domain concepts. They are **not** implemented or emitted in v0.1. |
| POD-10 | Future **Decision** objects must support: evidence, uncertainty, risk, counter-thesis, invalidation conditions, entry/exit scenarios, and position sizing. |
| POD-11 | **Roadmap** is: Research Foundation → Quantitative Intelligence → Predictive Intelligence → AI Decision Support → Paper Trading → Potential Broker Integration. |
| POD-12 | The architecture **must support this progression without requiring a major redesign**. |
| POD-13 | **All v0.1 exclusions in §8 are preserved**, except where this table explicitly changes them (it does not move options/crypto, predictions, or decisions into v0.1; it only requires extensibility and named future concepts). |

Closed relative to the previous draft: primary persona (was D1), horizon definitions (was D2), v0.1 emits no recommendations or predictions (was the v0.1 part of D15), one long-only manual book, USD, and the roadmap sequence.

---

## 5. Ambiguities identified in the brief

The product brief and engineering rules left material gaps. Product-owner review closed several. Remaining gaps must not be silently filled by implementation.

| # | Ambiguity | Why it matters | Stance |
| --- | --- | --- | --- |
| A1 | **Who is the primary user?** | UX, compliance, data cost, feature depth. | **Closed (POD-1).** Experienced / self-directed individual. |
| A2 | **Is Atlas giving investment advice?** | Regulatory, disclaimer, UX. | v0.1 is research and record-keeping, **not** personalised buy/sell advice. Future Decision objects are still not advice unless a later legal decision says otherwise. |
| A3 | **What do short / medium / long term mean?** | Analysis cannot be tested without horizons. | **Closed (POD-4).** See §10. |
| A4 | **Is “analysis” descriptive or predictive?** | Predictive work requires model cards, OOS evaluation, no look-ahead. | **Closed for v0.1 (POD-5).** Descriptive and interpretive. Predictions are a later domain (Predictive Intelligence). |
| A5 | **Research vs decision support vs portfolio management.** | Scope explosion if all land in MVP. | **Closed for v0.1 (POD-5, POD-11).** v0.1 = Research Foundation. Decision support is a later stage. |
| A6 | **Universe:** all listed US equities and ETFs, or a subset? | Data cost, coverage, quality. | v0.1: major-exchange US common stock and ETFs; delisted/OTC out of scope. Exact vendor/universe still TBD (D3/D4). |
| A7 | **Market data freshness:** real-time, delayed, or end-of-day? | Cost, SLAs, expectation, legal. | v0.1: delayed or EOD. No live streaming quotes. Vendor choice still TBD (D3). |
| A8 | **Portfolio model:** accounts, tax lots, cash, shorts, options? | Schema, UX, P&amp;L. | **Partially closed (POD-3, POD-6).** One long-only book; no shorts/options/crypto in v0.1. Cash and cost-basis method still TBD (D5, D6). |
| A9 | **Corporate actions** on a manual book. | Incorrect quantities/P&amp;L if ignored. | v0.1: user-corrected quantities. Automated application is post-MVP. |
| A10 | **AI research inputs.** | Quality, licensing, hallucination. | v0.1: structured market/fundamentals plus a **narrow**, sourced summarisation path that produces Evidence. Exact corpus TBD (D7). |
| A11 | **Business model, pricing, and access.** | Auth, tenancy, rate limits. | v0.1: authenticated private/beta users. Pricing out of scope. |
| A12 | **Success metrics.** | Cannot judge whether MVP worked. | Proposed in §18. Unresolved until D13. |
| A13 | **Recommendation / Decision objects.** | Engineering rules require every recommendation to have an outcome. | **Closed for v0.1 (POD-5, POD-9).** No Predictions or Decisions emitted. Future Decision shape is constrained by POD-10. |
| A14 | **International users** trading US markets. | Tax, ToS, data redistribution. | Unresolved. Do not block v0.1 on geo; do not claim global compliance. |
| A15 | **Paper trading and broker integration** details. | Must not leak into MVP UX. | Excluded from v0.1. Named as late roadmap stages (POD-11). Fill/broker details TBD in later PRDs. |
| A16 | **When Market Context ships.** | Named as first-class but not v0.1. | Future concept (POD-7). Likely Quantitative Intelligence. Exact contents TBD. |
| A17 | **Instrument identifiers for later options/crypto.** | Extensibility (POD-6, POD-12). | v0.1 ships equities/ETFs only. Domain identifiers and holding types must not be hard-closed to two classes. |

---

## 6. Remaining working assumptions

Items in §4 are **decisions**, not assumptions. The following are still **not facts**. Each should be accepted, rejected, or replaced before implementation.

1. **Web-only**, authenticated, single-user accounts (no household sharing, no adviser/client model), consistent with ADR-001.
2. **Deterministic numbers** (weights, P&amp;L vs cost) are calculated in software. LLMs summarise and interpret; they do not compute portfolio maths or invent Evidence sources.
3. **Delayed or end-of-day market data is acceptable** for v0.1. Users will be told data is not real-time.
4. **English-language UI** and US-market conventions (ticker, exchange, regular session).
5. **Not a registered investment adviser product** in v0.1. Persistent disclaimer: informational only; not advice; markets are uncertain.
6. **Private/beta distribution** is enough for v0.1. Public growth, billing, and self-serve onboarding polish are later.
7. **Raw vendor payloads are preserved** (engineering rule). Users may not see raw payloads; the system must still show *as-of* quotes and Evidence.
8. **Railway + modular monolith + PostgreSQL** (ADR-001) is implementation context, not a user-facing requirement. This PRD requires a web application with durable storage and auditable Evidence, plus domain boundaries that can absorb later intelligence objects.
9. **Cash is optional** in the v0.1 book until D5 is decided.
10. **Average cost is optional** (not tax lots) until D6 is decided.
11. **v0.1 Evidence** is persisted and shown as provenance on sourced research; a full Evidence graph explorer is not required to ship the foundation.
12. **Market Context, Prediction, and Decision** may exist as reserved domain names and extension points in design, but **no user-facing objects of those types ship in v0.1**.

---

## 7. Unresolved decisions (product owner)

Implementation must not invent answers to these. They still require an explicit human decision.

| ID | Decision | Options (illustrative) | Impact if delayed |
| --- | --- | --- | --- |
| D3 | Market-data vendor and delayed vs EOD vs real-time | TBD | Cost, SLA, legal, UI |
| D4 | Instrument universe cutoff | S&amp;P 500 + major ETFs vs all major-exchange listings | Coverage, data quality |
| D5 | Whether cash is a first-class holding | Cash row vs equity-only book | Weights, “100% invested” bias |
| D6 | Cost basis: required vs optional; average cost vs lots | Optional average cost (proposed) vs tax lots | P&amp;L meaning |
| D7 | AI corpus for v0.1 | Prices+fundamentals only vs +SEC filings vs +news | Hallucination and licensing risk |
| D8 | Whether v0.1 includes any alerting | None (proposed) vs price/research alerts | Scope, ops, notification stack |
| D9 | Auth identity provider | Email/password vs magic link vs SSO | Security and beta ops |
| D10 | Retention of Evidence and research artifacts | Forever vs rolling window | Storage, “what did I believe then” |
| D11 | Benchmark for portfolio snapshot | None vs SPY vs user-chosen | Interpretation of “performance” |
| D12 | Geographic eligibility | US persons only vs global | Legal |
| D13 | North-star metric for v0.1 | See §18 | Whether MVP is “done” |
| D14 | Name and legal framing of the product | “Research tool” vs “decision support” in v0.1 UI copy | User expectation and liability |
| D16 | Market Context contents and first shipping stage | Indices, rates, breadth, calendar, etc. | Quantitative Intelligence PRD |
| D17 | Whether holdings/notes may be sent to a third-party LLM | Minimise / never send cost basis (proposed) | Privacy, consent copy |
| D18 | Canonical instrument identifier strategy for later options and crypto | Occupiable type + venue + symbol (proposed) vs later rewrite | POD-6, POD-12 |

Closed and removed from this table: D1 (persona → POD-1), D2 (horizons → POD-4), D15 for v0.1 (no recommendations/predictions → POD-5, POD-9). When Decision objects are allowed to be *emitted* is answered for v0.1 (never) and sequenced by POD-11 (AI Decision Support stage). Exact outcome-scoring mechanics remain for that later PRD.

---

## 8. MVP exclusions

The following remain **out of Atlas v0.1**. They must not be partially smuggled in as unnamed UI. POD-13 preserves this list except for the extensibility and naming requirements in §4.

| Excluded capability | Rationale |
| --- | --- |
| Personalised buy/sell/hold recommendations | POD-5. No Decision objects in v0.1. |
| Specific entry zones | AI Decision Support stage (POD-10, POD-11). |
| Exit scenarios (as prescriptions) | Same. Users may *record* their own thesis notes; Atlas must not prescribe exits in v0.1. |
| Position sizing engine | Same. Required on future Decision objects, not in v0.1. |
| ML / statistical return or price predictions | POD-5, POD-9. Predictive Intelligence is a later stage. |
| Historical analogue matching | Easy to overfit; high research cost. |
| Portfolio optimisation (mean-variance, etc.) | Sensitive to inputs; easy to present as a “correct” book. |
| Paper trading | Later roadmap stage; needs order semantics, fills, cash ledger. |
| Broker integration / live trading | Final named stage; not committed. |
| Shorts, leverage, non-US listings | Expands instrument and risk model; not needed to prove the foundation. |
| Options and crypto **as user-facing instrument classes** | POD-6: out of v0.1. **Not** an excuse to hard-close the domain model to equity/ETF only. |
| Automated corporate-action processing | v0.1 is user-maintained quantities. |
| Tax-lot accounting, tax-loss harvesting | Complexity without proving the core loop. |
| Multi-portfolio, household, adviser/client | POD-3: one book. Tenancy and compliance jump. |
| Real-time streaming quotes and Level 2 | Cost and SLA; not required for research. |
| Social, sharing, public research feed | Privacy and quality control. |
| Native mobile apps | ADR-001: web-only initially. |
| Push/email alerting (unless D8 says otherwise) | Can wait until the research loop exists. |
| Billing, public self-serve growth, marketing site as product | Distribution, not v0.1 capability. |
| Factor risk, VaR, stress tests as a full risk engine | Thin concentration view is enough for v0.1 (see F-08). |
| User-facing **Market Context** object | POD-7: first-class *future* concept. |
| User-facing **Prediction** object | POD-5, POD-9. |
| User-facing **Decision** object | POD-5, POD-9. |

---

## 9. Product risks

| ID | Risk | Likelihood | Impact | Mitigation in v0.1 |
| --- | --- | --- | --- | --- |
| R1 | Users treat research language as advice or as a forecast | High | High (trust, legal, harm) | No Prediction or Decision objects; mandatory uncertainty language; disclaimer; review of AI copy. |
| R2 | LLM fabricates facts, numbers, or sources | High | High | LLMs do not compute portfolio maths; Evidence requires sources; refuse unsourced claims; store artifacts. |
| R3 | Incorrect P&amp;L or weights (manual book + corporate actions) | Medium | High | Deterministic tested calculations; show as-of time; user-editable quantities; label P&amp;L as vs cost basis. |
| R4 | Scope creep into trading and signals | High | High | §8 exclusions; no order-ticket UX; no entry/exit widgets. |
| R5 | Data vendor cost, redistribution limits, or coverage holes | Medium | High | Delayed/EOD; subset universe until D3/D4; degrade gracefully when a ticker has no data. |
| R6 | Look-ahead or stale-as-fresh presentation | Medium | High | Every quote and Evidence record shows timestamp and source; no “current” without as-of. |
| R7 | Building Predictive Intelligence before Research Foundation and Quantitative Intelligence exist | Medium | High | POD-5, POD-11. Predictions are a named later stage. |
| R8 | Weak activation: users never maintain the manual portfolio | Medium | Medium | Low add-holding friction; research without a portfolio; watchlist as on-ramp. |
| R9 | Security: credentials, PII, portfolio confidentiality | Medium | High | Auth required; no secrets in client; server-side authorisation. |
| R10 | Horizons used as implicit forecasts | Medium | Medium | POD-4 is closed; copy and AC must treat lenses as evidence organisation, not three models. |
| R11 | Over-promising “portfolio management” | Medium | Medium | v0.1 copy: “manually maintained portfolio”, not “managed”. |
| R12 | v0.1 schemas that cannot accept Market Context, Evidence citations, Prediction, or Decision later | Medium | High | POD-12; §20; NFR-15. Evidence is first-class now so later objects can cite it. |
| R13 | Hard-coding equity/ETF so options and crypto require a rewrite | Medium | High | POD-6; D18; instrument class as an extensible type, not a closed pair. |
| R14 | Outcome tracking never gets built, blocking Decision features | Medium | High | Do not emit Decisions until the AI Decision Support PRD defines outcome scoring. |

---

## 10. Horizon definitions (approved — POD-4)

These are analysis *lenses* in v0.1, not prediction windows. Future Prediction and Decision objects must use the same horizon vocabulary.

| Horizon | Definition | What v0.1 may show | What v0.1 must not show |
| --- | --- | --- | --- |
| Short-term | 1–20 trading days | Recent price/volume context, near-term events if sourced (earnings date, known ex-div), very recent news summaries | Day-trade signals, “will go up this week” |
| Medium-term | 1–6 months | Trend vs recent range, upcoming scheduled events, fundamental snapshot changes | Target prices, timed entry zones |
| Long-term | 1+ years | Business/fund description, multi-year price and basic fundamental history, ETF objective/holdings summary where available | Intrinsic-value “fair price” as a recommendation |

If a statement cannot be tied to a horizon and to Evidence, it does not belong on that lens.

---

## 11. Personas

### 11.1 Primary — experienced / self-directed individual investor (POD-1)

- Holds or intends to hold US stocks and ETFs.
- Does their own reading; distrusts tip culture; will not treat Atlas as a black box.
- Will type tickers and quantities; will not connect a broker in v0.1.
- Needs: one place to see the book, inspect a name, and read sourced research by horizon.
- Pain: scattered tools; no record of what was known when; false precision elsewhere.

### 11.2 Secondary — “Thesis keeper”

- Same primary persona, but writes short notes (“why I hold VOO / why I am watching NVDA”).
- Needs: notes attached to ticker and date, not a social feed.

### 11.3 Explicitly out of v0.1

- Day trader / scalper (needs real-time, execution, microstructure).
- Registered adviser managing client accounts.
- Institutional PM / quant researcher (needs API-first research platform, factor library, production ML).
- Beginner who needs education-first onboarding (may use Atlas later; v0.1 should not be a course).

---

## 12. Core user journeys (v0.1)

Each journey is in-scope for MVP unless marked later.

### J1 — Enter safely

User creates an account, sees that Atlas is not advice and does not claim certainty, and reaches an empty home (watchlist + empty portfolio) without being forced to connect a broker.

### J2 — Identify an instrument

User searches a US ticker (equity or ETF), opens an instrument page, and sees identity (name, type, exchange if known), as-of price in USD, and a historical price chart with timestamps.

### J3 — Watch without owning

User adds/removes tickers on a watchlist and returns later to the same list.

### J4 — Record the real book

User adds, edits, and removes holdings on **the** long-only portfolio (ticker, quantity, optional average cost, optional acquired-as-of date). The book persists across sessions.

### J5 — See a honest snapshot

User opens the portfolio view and sees position weights, optional P&amp;L vs cost (only where cost exists), as-of valuation time in USD, and a simple concentration signal. Missing data is labelled, not zero-filled silently.

### J6 — Read horizon-tagged research

User opens short / medium / long lenses on an instrument and sees Evidence organised by horizon, with sources and timestamps. Uncertainty is visible. No buy/sell directive.

### J7 — Trace a claim

User can open Evidence provenance for a generated research artifact: generated-at time, model/prompt version identifier, and listed sources. If a source is missing, the artifact is not presented as factual.

### J8 — Keep a thesis note (minimum)

User attaches a private dated note to a ticker. Atlas does not grade or auto-convert the note into a Decision.

### J9 — Degrade when data is missing (required)

User looks up an unsupported or unknown ticker and sees a clear “not in universe / no data” state, not a hallucinated profile.

**Post-v0.1 journeys (not J1–J9):** view Market Context, consume a Prediction, inspect a Decision (evidence, uncertainty, risk, counter-thesis, invalidation, entry/exit, size), paper-fill, broker sync, analogue matching, auto-rebalance.

---

## 13. Feature analysis

For every candidate feature: user value, complexity, dependencies, risk, MVP recommendation.

Scale: Complexity and risk are **Low / Medium / High**.

### F-01 Account and session

- **User value:** Private books and research; beta can be access-controlled.
- **Complexity:** Medium (auth, session, password reset or magic link).
- **Dependencies:** D9.
- **Risk:** Medium (account takeover, leaked holdings).
- **MVP:** **In.** Non-negotiable for a portfolio product.

### F-02 Legal / uncertainty framing

- **User value:** Sets correct expectations; reduces harm from over-trust.
- **Complexity:** Low (copy + persistent chrome).
- **Dependencies:** D14.
- **Risk:** High if omitted (R1).
- **MVP:** **In.** Treat certainty language in product copy as a defect.

### F-03 Instrument search and profile (US equity / ETF)

- **User value:** Core of market intelligence; without this there is no research workstation.
- **Complexity:** Medium (universe, identifiers, disambiguation).
- **Dependencies:** D3, D4, D18.
- **Risk:** Medium (wrong identifier, ETF vs stock confusion).
- **MVP:** **In.** Must distinguish ETF vs common stock in the UI. Instrument class must be modelled as extensible (POD-6), even though only equity and ETF are offered.

### F-04 Market data display (as-of price, history chart)

- **User value:** Shared factual substrate for all research.
- **Complexity:** Medium (vendor, adjustments, charting).
- **Dependencies:** D3; corporate-action-adjusted history policy.
- **Risk:** Medium (stale-as-fresh, unadjusted splits).
- **MVP:** **In**, delayed or EOD, USD, with visible as-of. Split-adjustment policy must be labelled.

### F-05 Watchlist

- **User value:** Research without requiring a filled portfolio (mitigates R8).
- **Complexity:** Low.
- **Dependencies:** F-03.
- **Risk:** Low.
- **MVP:** **In.**

### F-06 Manual portfolio CRUD

- **User value:** Makes intelligence personal; matches brief and POD-3.
- **Complexity:** Medium (validation, persistence, identifier integrity).
- **Dependencies:** F-03; D5, D6.
- **Risk:** Medium (wrong share counts).
- **MVP:** **In.** One long-only book; quantity; optional average cost and acquired date.

### F-07 Portfolio snapshot (weights, optional P&amp;L vs cost)

- **User value:** Answers “what do I actually hold?” without claiming professional performance reporting.
- **Complexity:** Medium (deterministic maths, missing quotes).
- **Dependencies:** F-04, F-06, D5, D6, D11.
- **Risk:** High if presented as GIPS-like performance (R3, R11).
- **MVP:** **In**, with explicit labels: not time-weighted return unless a proper TWR engine exists (it should not in v0.1). Simple P&amp;L vs optional average cost only. Currency USD.

### F-08 Simple concentration / risk awareness

- **User value:** Risk-aware product principle without a full risk engine.
- **Complexity:** Low–medium.
- **Dependencies:** F-07.
- **Risk:** Low if described as “weight concentration”, not “portfolio risk model”.
- **MVP:** **In (thin).** Example: top position weight; count of names; % in single ticker. No VaR, no factor model.

### F-09 Horizon-tagged research views

- **User value:** Organises evidence by POD-4 horizons.
- **Complexity:** Medium (content design, empty states).
- **Dependencies:** POD-4, F-04, F-10, F-11.
- **Risk:** High if horizons become implicit forecasts (R1, R10).
- **MVP:** **In**, as organisation of Evidence, not as three forecast models.

### F-10 AI research summarisation (sourced)

- **User value:** Speeds interpretation of public information without pretending to predict.
- **Complexity:** High (corpus, eval, provenance, cost).
- **Dependencies:** D7, D10, D17; LLM provider; F-03/F-04; F-11.
- **Risk:** High (R2).
- **MVP:** **In, narrowly.** Allowed: summarise *provided* sourced snippets; extract what is already in structured fields; emit Evidence. Forbidden: unsourced facts; invented numbers; Predictions; Decisions.

### F-11 Evidence (first-class, POD-8)

- **User value:** Explainability now; citation target for future Market Context, Prediction, and Decision objects (POD-12).
- **Complexity:** Medium.
- **Dependencies:** F-10; D10.
- **Risk:** Low–medium (storage). Higher if Evidence is only buried in LLM transcripts (R12).
- **MVP:** **In.** Every sourced research claim the product presents as factual is backed by an Evidence record (source, as-of, optional instrument, optional horizon). User can view provenance. A dedicated Evidence-graph explorer is not required in v0.1.

### F-12 Private ticker notes

- **User value:** Thesis keeper; captures user intent without Atlas deciding.
- **Complexity:** Low.
- **Dependencies:** F-03, auth.
- **Risk:** Low.
- **MVP:** **In (minimum):** body + timestamp + ticker. No auto-conversion into a Decision.

### F-13 Data-missing and unsupported-universe states

- **User value:** Prevents hallucinated coverage; honest product.
- **Complexity:** Low.
- **Dependencies:** D4.
- **Risk:** High if skipped (R2, R5).
- **MVP:** **In.**

### F-14 Specific entry zones

- **User value:** High at AI Decision Support.
- **Complexity:** High.
- **Dependencies:** Decision object (POD-10); outcome loop.
- **Risk:** High (advice, false precision).
- **MVP:** **Out.** Field on future Decision; not a v0.1 widget.

### F-15 Exit scenarios (prescriptive)

- **User value:** High later.
- **Complexity:** High.
- **Dependencies:** Same as F-14.
- **Risk:** High.
- **MVP:** **Out.** User notes may mention the user’s own exit plan (F-12).

### F-16 Position sizing

- **User value:** High later.
- **Complexity:** High (risk, constraints, cash).
- **Dependencies:** Decision object (POD-10).
- **Risk:** High.
- **MVP:** **Out.**

### F-17 Historical analogues

- **User value:** Medium (story-rich, statistically fragile).
- **Complexity:** High.
- **Dependencies:** Clean history, methodology, careful UX.
- **Risk:** High (narrative overfitting).
- **MVP:** **Out.**

### F-18 Predictions (domain object)

- **User value:** High if honest and evaluated; harmful if not.
- **Complexity:** High.
- **Dependencies:** `AGENTS.md` modelling standard; Evidence; likely Market Context; outcome tracking.
- **Risk:** High.
- **MVP:** **Out (POD-5, POD-9).** Must be a first-class type when it ships, not a sentence in a research pane.

### F-19 Portfolio optimisation

- **User value:** Medium–high later.
- **Complexity:** High.
- **Dependencies:** Returns, covariance, constraints.
- **Risk:** High.
- **MVP:** **Out.**

### F-20 Paper trading

- **User value:** High in its roadmap stage.
- **Complexity:** High (ledger, fills, corporate actions).
- **Dependencies:** Instrument + cash model; later, Decision-aware execution semantics.
- **Risk:** Medium–high (users confuse paper with live or with research).
- **MVP:** **Out.**

### F-21 Broker integration / live trading

- **User value:** High eventually.
- **Complexity:** Very high.
- **Dependencies:** Paper trading lessons; security; legal.
- **Risk:** Very high.
- **MVP:** **Out.** Not committed.

### F-22 Alerts

- **User value:** Medium.
- **Complexity:** Medium.
- **Dependencies:** D8.
- **Risk:** Medium (noise, missed-alert liability).
- **MVP:** **Out** unless D8 explicitly pulls a single alert type in. Default: out.

### F-23 Benchmarked performance reporting

- **User value:** Medium.
- **Complexity:** High if done properly (TWR, cash flows).
- **Dependencies:** D11; cash flows; corporate actions.
- **Risk:** High (misleading performance).
- **MVP:** **Out.**

### F-24 Market Context (domain object)

- **User value:** Shared environment for later quantitative and predictive stages.
- **Complexity:** Medium–high (definitions, as-of snapshots).
- **Dependencies:** D16; market data.
- **Risk:** Medium if invented ad hoc inside LLM text instead of as a typed snapshot.
- **MVP:** **Out as a product surface (POD-7).** Architecture must leave a place for as-of Market Context so Evidence, Predictions, and Decisions can cite it later.

### F-25 Decision (domain object)

- **User value:** Traceable, uncertain, evidence-backed decision support.
- **Complexity:** High.
- **Dependencies:** Evidence; typically Prediction and Market Context; POD-10 fields; outcome scoring.
- **Risk:** High.
- **MVP:** **Out (POD-5, POD-9).** When it ships, it is not a chat reply; it is the object in §20.

---

## 14. MVP scope summary

**Atlas v0.1 = Research Foundation** (manual US equity/ETF book + sourced research + Evidence):

1. Authenticated web app (F-01).
2. Persistent not-advice / uncertainty framing (F-02).
3. US equity and ETF search + profile (F-03), with an extensible instrument-class model (POD-6).
4. As-of quotes and historical chart in USD (F-04).
5. Watchlist (F-05).
6. One manual long-only portfolio CRUD (F-06).
7. Portfolio snapshot: weights, optional P&amp;L vs cost, as-of time (F-07).
8. Thin concentration display (F-08).
9. Short / medium / long evidence lenses (F-09) using POD-4.
10. Narrow, sourced AI summarisation (F-10) producing Evidence (F-11).
11. Private ticker notes (F-12).
12. Honest empty/unsupported states (F-13).

**Atlas v0.1 does not include** F-14 through F-25 as user-facing capabilities, and does not include anything in §8.

Roadmap mapping (POD-11):

| Stage | Product intent | This PRD |
| --- | --- | --- |
| Research Foundation | Book, instruments, horizon research, Evidence | **v0.1** |
| Quantitative Intelligence | Deterministic analytics; likely first landing of Market Context | Future PRD |
| Predictive Intelligence | First-class Prediction objects; full modelling standard | Future PRD |
| AI Decision Support | First-class Decision objects (POD-10) with outcomes | Future PRD |
| Paper Trading | Simulated execution against the same evidence trail | Future PRD |
| Potential Broker Integration | Broker-connected execution | Future PRD; not committed |

v0.1 design must not force a major redesign to climb this ladder (POD-12).

---

## 15. Functional requirements (v0.1)

Requirements are testable. “The system” means the Atlas product as experienced by an authenticated user unless noted.

### Identity and framing

- **FR-1** A user can register and sign in using the identity method chosen in D9.
- **FR-2** A user can sign out. Subsequent access to portfolio and notes requires authentication.
- **FR-3** Unauthenticated users cannot read or mutate another user’s portfolio, watchlist, notes, Evidence, or research history.
- **FR-4** The product persistently displays that Atlas is informational, is not investment advice, and does not claim certainty about future market movements.
- **FR-5** AI-generated text that asserts a future price, return, or “will/won’t” market outcome without qualification is a defect. Presenting such text as a Prediction or Decision is also a defect in v0.1.

### Universe and instruments

- **FR-6** A user can search instruments by ticker (and by name if the vendor supports it) within the v0.1 US equity and ETF universe.
- **FR-7** The instrument page shows at least: ticker, name, instrument type (equity or ETF), and data as-of timestamp when a quote exists.
- **FR-8** If an identifier is outside the universe or has no data, the UI states that plainly and does not invent a profile (J9).
- **FR-8a** v0.1 does not offer options or crypto instruments. The instrument and holding model must still allow additional classes later without replacing the portfolio, Evidence, or research identity scheme (POD-6, POD-12, D18).

### Market data

- **FR-9** Where a quote is shown, the UI shows value, currency (USD), and as-of time (and delay notice if data is delayed).
- **FR-10** A user can view a historical price chart for a supported instrument, with time range labelled. Adjustment policy (split-adjusted or not) is visible.
- **FR-11** The product must not present delayed or EOD data as live.

### Watchlist

- **FR-12** A user can add a supported instrument to a watchlist, see it listed, and remove it. The list persists.

### Portfolio book

- **FR-13** A user has exactly one portfolio in v0.1. They can add a holding: supported ticker, positive quantity, optional average cost per share in USD, optional acquired-on date.
- **FR-14** A user can edit quantity and optional cost/date, and can delete a holding.
- **FR-15** Quantity and cost calculations are performed deterministically in application logic, not by an LLM.
- **FR-16** The portfolio view shows each holding’s last available price (if any), market value (if price exists), and weight as a percentage of the summed market value of holdings that have a price. Holdings without a price are listed and excluded from the weight denominator, with a visible reason.
- **FR-17** If average cost is present and a price exists, the UI may show simple unrealised P&amp;L vs that cost. It must label this as vs user-entered average cost, not as audited performance.
- **FR-18** v0.1 does not apply corporate actions automatically. Help or empty-state copy must tell the user they are responsible for updating quantities after splits and similar events.

### Concentration

- **FR-19** The portfolio view shows at least one concentration statistic derived from current weights (e.g. largest holding weight and/or number of holdings). It must not be labelled as a full risk model.

### Research lenses

- **FR-20** An instrument has three research lenses: short-term (1–20 trading days), medium-term (1–6 months), long-term (1+ years).
- **FR-21** Each lens shows only content that is either structured data or sourced interpretive text backed by Evidence. Empty lenses are allowed; they must not be backfilled with generic model chatter.
- **FR-22** Interpretive text includes uncertainty and does not issue buy, sell, hold, entry, exit, or size directives.

### Evidence

- **FR-23** Every AI-generated research artifact that is shown as sourced research stores Evidence: generated-at timestamp, model or prompt version identifier, source list used, optional instrument, optional horizon, and output. Sources are first-class fields, not only prose inside the output.
- **FR-24** The user can view Evidence provenance for a displayed artifact (at least generated-at, version identifier, and sources).
- **FR-25** If the model cannot support a statement from provided sources, the product must say so rather than guess, and must not create Evidence that implies a source it did not use.

### Notes

- **FR-26** A user can create, view, edit, and delete a private note on an instrument. Notes have a timestamp.

### Explicit non-requirements (v0.1)

- **FR-N1** No recommendation, signal, target price, entry zone, exit prescription, or position size output.
- **FR-N2** No paper or live orders, positions from brokers, or fill simulation.
- **FR-N3** No Prediction object and no ML forecast of returns, prices, or classifications presented as model output.
- **FR-N4** No optimiser-proposed book.
- **FR-N5** No user-facing Market Context object and no user-facing Decision object.
- **FR-N6** No options or crypto holdings, quotes, or research surfaces.

---

## 16. Non-functional requirements (v0.1)

These are product NFRs for a beta research app, not a production trading venue.

| ID | Area | Requirement |
| --- | --- | --- |
| NFR-1 | Correctness | Deterministic calculations (value, weight, simple P&amp;L vs cost) are unit-testable and must match a specified formula. |
| NFR-2 | Explainability | Quotes, charts, and Evidence show as-of / generated-at times. |
| NFR-3 | Honesty | No UI copy that claims certainty of future returns or that Atlas “beats the market”. |
| NFR-4 | Security | Secrets are not in source control or client bundles. Authorisation is enforced server-side. Passwords, if used, are stored with a standard slow hash (implementation detail, but product requires “credentials are not recoverable as plaintext”). |
| NFR-5 | Privacy | One user cannot access another user’s book, notes, or Evidence. |
| NFR-6 | Auditability | Evidence in FR-23 is retained for the D10 retention window (default proposal: retain for the life of the beta unless D10 says otherwise). |
| NFR-7 | Availability | Best-effort for private beta. Planned maintenance is acceptable. No 99.9% claim in v0.1. |
| NFR-8 | Data freshness | Documented in-product (EOD or delay in minutes). A freshness miss should show stale state, not silent old data labelled as now. |
| NFR-9 | Degradation | Vendor or LLM outage yields an explicit error state; the book still loads from Atlas storage. |
| NFR-10 | Performance | Instrument page and portfolio snapshot become usable within a few seconds under beta load for a book of ≤ 50 holdings (proposal; not a public SLA). |
| NFR-11 | Accessibility | Keyboard-reachable primary flows (search, add holding, open instrument). Full WCAG certification is not a v0.1 gate unless the owner adds it. |
| NFR-12 | Internationalisation | English only in v0.1. Currency display is USD (POD-2). |
| NFR-13 | Look-ahead | No feature may use future information relative to the displayed as-of time. |
| NFR-14 | Testability | Each FR in §15 has at least one acceptance test path (manual for beta is acceptable; automated for calculation and authz is required when those modules exist). |
| NFR-15 | Extensibility | Adding instrument classes (options, crypto) and intelligence objects (Market Context, Prediction, Decision) must not require replacing the portfolio book, user identity, Evidence identity, or horizon vocabulary. v0.1 may ignore those classes; it may not paint over the extension joints (POD-6, POD-12). |
| NFR-16 | Domain separation | Deterministic calculation, sourced Evidence, and (later) Prediction/Decision logic remain separable. LLMs must not become the system of record for numbers. |

---

## 17. Acceptance criteria (v0.1)

A build meets v0.1 only if **all** of the following pass. Optional polish does not substitute.

### AC-Identity

1. Given a new user, when they complete sign-up and sign-in, then they see an empty or user-owned watchlist and portfolio, not another user’s data.
2. Given a signed-in user, when they sign out, then portfolio and notes URLs do not return that user’s data to an unauthenticated client.

### AC-Framing

3. Given any authenticated app shell, then not-advice and no-certainty framing is visible without hunting through a legal-only footer maze (footer-only is insufficient if the research pane can be read without seeing it at least once per session).
4. Given an AI research pane, then the copy does not contain unhedged directives (“buy”, “sell”, “enter at”, “you should”) as product behaviour. If a model emits them, they are not shown (filtered or regenerated with failure state).

### AC-Instrument

5. Given a supported US equity ticker, when the user searches and opens it, then name, type equity, and as-of quote or a clear no-quote state appear.
6. Given a supported US ETF ticker, then type ETF is shown (not as a generic “stock”).
7. Given a garbage or out-of-universe symbol, then the user sees unsupported/no-data, not a fabricated company.

### AC-Market data

8. Given a supported instrument with history, when the user opens the chart, then they can see that prices are historical and the as-of / range is labelled.
9. Given delayed or EOD data, then the UI does not say “live” or “real-time”.
10. Given a quote, then currency is USD.

### AC-Watchlist

11. Given a supported ticker, when the user adds it to the watchlist and reloads, then it is still present. When they remove it and reload, then it is gone.

### AC-Portfolio

12. Given a supported ticker, when the user adds quantity 10 with optional cost, then the holding appears after reload with the same quantity and cost.
13. Given two holdings with prices, then displayed weights sum to 100% of the priced book (within ordinary floating-point display rounding), and the formula is the one specified for FR-16.
14. Given a holding with no price, then it is visible and does not silently enter weights as zero without explanation.
15. Given a holding with cost and price, then P&amp;L vs cost matches `(price − cost) × quantity` (or a written equivalent if cost is per share), and is labelled as vs user cost.
16. Given an LLM is available, when portfolio weights are shown, then those numbers are not taken from model text (verified by test of the calculation module).
17. Given a signed-in user, then they cannot create a second portfolio in v0.1.

### AC-Concentration

18. Given a book where one name is 40% of priced market value, then the concentration view reports that largest weight at 40% (within rounding).

### AC-Research and Evidence

19. Given a supported instrument, when the user opens each of the three lenses, then they see a distinct lens labelled with the POD-4 horizon (not one undifferentiated dump labelled three ways) or an explicit empty state per lens.
20. Given an AI artifact is shown as sourced research, when the user opens provenance, then they see generated-at, version identifier, and source list as Evidence fields.
21. Given sources are empty, then the product does not display the output as sourced research and does not mint Evidence that claims a source.

### AC-Notes

22. Given an instrument, when the user saves a note and reloads, then the note body and a timestamp are present. When they delete it, then it is gone.

### AC-Exclusions (negative tests)

23. No screen in v0.1 offers place-order, paper-trade, broker-connect, target-price, entry-zone, optimiser, predicted-return, Market Context dashboard, Prediction, or Decision as a user-facing action.
24. No user-visible “Atlas recommends” or “Atlas predicts” object exists.
25. No options or crypto instrument can be added as a holding or watchlist item in v0.1.

---

## 18. Proposed success metrics (pending D13)

v0.1 is a learning product. Vanity traffic is not success.

**Activation (proposal):** Within a beta cohort, a user is activated if in 14 days they (a) have ≥ 1 holding **or** ≥ 3 watchlist names, and (b) have opened at least one instrument research lens.

**Quality (proposal):**

- Zero shipped certainty-claim defects in AI copy after a defined review sample.
- Calculation tests for weights and P&amp;L remain green.
- Unsupported-ticker path never returns a fabricated issuer name in tests.
- Sourced research panes always expose Evidence provenance in the sampled set.

**Learning (proposal):** Qualitative: can a user explain, after one session, what Atlas will *not* do (no advice, no predictions, no live data claim, no auto corporate actions)?

Do not use simulated P&amp;L of a model as a v0.1 success metric — there is no Prediction object in v0.1.

---

## 19. Dependencies Atlas does not own (called out)

- Market data vendor contract, symbols, delays, and redistribution rules (D3/D4).
- LLM provider availability, logging policy, and data-use terms (D17).
- SEC / news content licensing if D7 includes filings or news.
- Railway or other host (ADR-001); not a user requirement.

**Product rule:** If holdings or notes would be sent to a third-party LLM, the user must be able to know that research is third-party processed. Exact consent copy is a D17/legal decision. Default proposal: minimise holdings in prompts; never send cost basis unless required.

---

## 20. Future Intelligence Architecture

This section is a **product domain contract**, not an implementation spec. v0.1 must leave these joints usable (POD-12). It must not implement Prediction, Decision, or a user-facing Market Context object (POD-5, POD-7, POD-9).

### 20.1 Why this exists

If Research Foundation stores sources only as chat prose, Quantitative Intelligence will invent a second “facts” table, Predictive Intelligence will invent a third, and Decision Support will not be able to cite a stable record. That is the major redesign POD-12 forbids.

The progression is additive:

**Research Foundation → Quantitative Intelligence → Predictive Intelligence → AI Decision Support → Paper Trading → Potential Broker Integration.**

Each stage consumes the previous stage’s objects. It does not replace them.

### 20.2 First-class concepts

| Concept | Role | v0.1 |
| --- | --- | --- |
| **Instrument** | Tradeable (or later non-tradeable) identity. v0.1: US equity, US ETF. Later: options, crypto, others without new user/portfolio identity systems. | Implemented (equity/ETF only). |
| **Portfolio** | The user’s book. v0.1: one manual long-only USD book. | Implemented. |
| **Evidence** | A sourced, time-stamped claim or excerpt the system is willing to treat as an input to later reasoning. Not a prediction. Not a decision. | Implemented as domain concept and provenance (F-11). |
| **Market Context** | An as-of snapshot of the *environment* (market- or session-level), independent of a single name’s thesis. Examples to be defined in D16: index level, rates, breadth, calendar, risk regime. | Named only. Not a user-facing object. |
| **Prediction** | A versioned model output with defined target, horizon (POD-4), inputs (Evidence and/or Market Context), uncertainty, and later outcome. | Named only. Not emitted. |
| **Decision** | A traceable decision-support object, not a chat answer. Must include the POD-10 fields. | Named only. Not emitted. |

### 20.3 How they connect

```
Market Context (as-of environment)          [future]
        │
        │  cited by
        ▼
Evidence (sourced, as-of, optional instrument + horizon)   [starts v0.1]
        │
        │  consumed by
        ▼
Prediction (target, horizon, model version, uncertainty, cited Evidence / Context)  [Predictive Intelligence]
        │
        │  plus risk, counter-thesis, invalidation, entry/exit, sizing
        ▼
Decision (POD-10 fields; cites Evidence; may cite Prediction and Market Context)    [AI Decision Support]
        │
        │  may authorise a simulated or later live order
        ▼
Paper order / potential broker order        [late stages]
```

Rules:

1. **Evidence does not imply a Decision.** v0.1 may show Evidence without suggesting an action.
2. **A Prediction is not a Decision.** A forecast of a target over a horizon is incomplete as decision support until POD-10 fields exist and an outcome process exists.
3. **A Decision must cite Evidence.** It may also cite Market Context and one or more Predictions. It must not be an unsourced directive.
4. **Market Context is shared environment**, not a per-ticker sales pitch. Instrument research may *cite* it; it should not duplicate it inside every ticker page as a one-off paragraph.
5. **Horizons are shared vocabulary** (POD-4) across Evidence, Prediction, and Decision.
6. **Outcomes attach to Predictions and Decisions**, not to Evidence. Evidence can be true and a Decision still wrong.
7. **Paper trading and brokers consume Decisions (or explicit user orders),** not raw LLM text. They do not appear until their stages.
8. **Options and crypto** join as additional Instrument classes and, if needed, holding subtypes. They reuse Evidence / Market Context / Prediction / Decision; they do not get a parallel intelligence stack.

### 20.4 Future Decision object (POD-10) — required fields when it ships

When AI Decision Support is specified, a Decision is incomplete unless it includes:

| Field | Intent |
| --- | --- |
| Evidence | Cited Evidence IDs (and therefore sources and as-of times). |
| Uncertainty | Explicit, user-visible; no certainty of outcome. |
| Risk | What can go wrong, including portfolio-relevant risk where applicable. |
| Counter-thesis | The coherent opposing view; not a token disclaimer. |
| Invalidation conditions | What would make this Decision no longer hold. |
| Entry scenarios | Conditional, evidence-tied; not a hidden “buy now”. |
| Exit scenarios | Conditional; including invalidation-driven exits. |
| Position sizing | Size logic and constraints; deterministic maths outside the LLM. |

Also required by `AGENTS.md` when this object exists: model/version/inputs/timestamp, and a scheduled outcome. Unscored Decisions are incomplete features.

### 20.5 What each later stage should add (without rewriting v0.1)

| Stage | Adds | Must not do |
| --- | --- | --- |
| Quantitative Intelligence | Deterministic analytics; likely Market Context snapshots; richer concentration/factors as Evidence or Context, not as predictions. | Do not emit Predictions or Decisions. Do not call a factor a forecast. |
| Predictive Intelligence | Prediction objects with target, horizon, training/validation/OOS/baseline/version/metrics. | Do not skip model cards. Do not present a Prediction as a Decision. |
| AI Decision Support | Decision objects (POD-10) and outcome scoring. | Do not emit Decisions without Evidence, uncertainty, and invalidation. |
| Paper Trading | Cash/fill ledger; simulated orders, preferably from an explicit user action on a Decision or a manual ticket. | Do not treat research panes as tickets. |
| Potential Broker Integration | Connectivity, auth, live orders. | Do not commit this in v0.1 messaging. |

### 20.6 v0.1 design obligations (product, not code)

To avoid a major redesign:

- Persist **Evidence** as addressable records, not only as text inside a summary.
- Treat **instrument class** as extensible (equity, ETF, later option, crypto, …).
- Use **one horizon vocabulary** (POD-4).
- Keep **portfolio maths** out of the LLM.
- Do not create a v0.1 “recommendation-shaped” UI that later has to be retrofitted into Decision.
- Do not store the only copy of “why we said this” in a prompt log that Predictions cannot cite.

---

## 21. Approval checklist

Product-owner review has already recorded §4. Do not implement from this document until a human owner has also:

- [x] Primary persona (POD-1)
- [x] USD (POD-2)
- [x] One manual long-only portfolio (POD-3)
- [x] Horizons (POD-4)
- [x] v0.1 emits no recommendations or predictions (POD-5)
- [x] Options/crypto out of v0.1; architecture extensible (POD-6)
- [x] Future intelligence concepts and roadmap (POD-7–POD-12)
- [x] v0.1 exclusions preserved (POD-13)
- [ ] Remaining §6 assumptions accepted or replaced
- [ ] Each item in §7 closed or explicitly deferred (especially D3, D4, D7, D9, D18)
- [ ] D14 legal framing for v0.1 UI copy

**Change control:** Material scope additions (anything in §8 or F-14–F-25 as user-facing v0.1 features) require a new PRD version, not a quiet ticket. Adding extension *joints* for those features is required by POD-12 and is not a scope addition.
