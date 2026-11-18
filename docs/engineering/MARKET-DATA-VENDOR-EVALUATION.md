# Market-Data Vendor Evaluation (D3)

**Status:** Evaluation updated after Product Owner review. Freshness **CLOSED**.
Coverage (D4) **CLOSED**. Vendor **PROVISIONAL / PENDING commercial
confirmation**.
**Date:** 2026-08-28 (revision 2)
**Authority:** `docs/decisions/PRODUCT-OWNER-DECISIONS.md` (D3, D4). The PRD and
ADR-001 are unmodified. The decision register has **not** been updated to record
a final vendor selection.

**Outcome in one line:** v0.1 uses **15-minute delayed** market data across
**all major-exchange US common stocks and ETFs**; **Massive** is the
**preferred, provisional** vendor, pending commercial confirmation of
customer-facing display/redistribution rights together with full US market
coverage on a 15-minute delayed feed.

**No vendor has been finally selected. No subscription has been purchased. No
Massive adapter has been implemented.** This document is a
procurement/engineering evaluation only; it authorises no production provider
integration, and no market-data vendor code exists in the repository.

---

## 1. Four distinct questions (do not conflate)

Earlier revisions of this document blurred these. They are separate and a
vendor can pass one while failing another:

| Question | Meaning | Who answers it |
| --- | --- | --- |
| **Q1 Technical suitability** | Does the API deliver the data shapes Atlas needs (delayed quotes, daily bars, as-of timestamps, corporate actions, usable REST/rate limits)? | Engineering |
| **Q2 Commercial/display entitlement** | Is Atlas permitted to **display market data to its own end users** (customer-facing / redistribution), as distinct from an individual or internal-use plan? | Vendor commercial terms + Product Owner |
| **Q3 Full-market coverage** | Does the feed cover **every** US exchange (D4), not a sample, a single venue, or a partial-volume subset? | Vendor product definition |
| **Q4 Actual vendor selection** | Has Atlas committed to a vendor? | **Product Owner only** |

**Current state of Q4: NOT SELECTED.** Massive is *preferred and provisional*.
Q4 becomes closed only when a Product Owner records it in the decision
register, after Q2 and Q3 are confirmed in writing by the vendor.

---

## 2. Atlas requirements

Derived from D3 (15-minute delayed data), D4 (all major-exchange US common
stocks and ETFs), FR-11/AC-9 (freshness shown honestly, never presented as
live), and the principle that vendor detail stays behind an explicit port.

| # | Requirement | Maps to | Notes |
| --- | --- | --- | --- |
| R1 | US common stocks and ETFs on all major US exchanges | Q3 | D4; coverage holes must degrade honestly, never be fabricated |
| R2 | Intraday quotes at ~15-minute delay | Q1 | D3 closed on 15-minute delayed |
| R3 | Full-market / consolidated coverage, not a single venue or a volume sample | Q3 | A partial feed misrepresents the market for a user-facing product |
| R4 | Daily historical bars for the price-history chart | Q1 | Stage 4 history surface |
| R5 | Explicit as-of timestamps per quote and per bar | Q1 | Required to render cadence/as-of honestly (FR-11, AC-9) |
| R6 | Stated corporate-action handling (splits/dividends) | Q1 | Atlas must not mis-state adjusted vs unadjusted series |
| R7 | **Customer-facing display / redistribution rights** | Q2 | The blocking commercial requirement; see §8 |
| R8 | Cost proportionate to a pre-revenue v0.1 | Q2 | |
| R9 | Stable documented REST API with usable rate limits | Q1 | |
| R10 | Vendor replaceable without domain changes | Q1 | Must sit behind `MarketDataProvider` |

**Required entitlement, stated once and precisely:** customer-facing
display/redistribution rights **plus** broad/full US market coverage **plus**
15-minute delayed data. A vendor plan missing any one of the three does not
satisfy Atlas.

Non-requirements for v0.1: real-time/streaming, level 2 / order book, options,
crypto, OTC, non-US venues, fundamentals delivery (research corpus is D7).

---

## 3. Massive — preferred (PROVISIONAL / PENDING commercial confirmation)

### 3.1 Official findings

1. **Massive Business — $2,499/month baseline.**
2. **Massive Full Market Delayed — $499/month add-on**, providing **15-minute
   delayed trades and quotes from every US exchange**.
3. **Massive explicitly distinguishes customer-facing commercial/display use
   from individual plans.** This is the single most valuable finding in this
   revision: the distinction is stated by the vendor rather than left for Atlas
   to infer.
4. **Massive advertises startup discounts of up to 50% for the first year**,
   **subject to qualification** — not assumed, not applied to any budget
   figure below.

Indicative list cost for the combination Atlas requires (Business baseline plus
Full Market Delayed) is **$2,499 + $499 = $2,998/month** before any discount.
If a startup discount were granted at the advertised ceiling the first-year
figure would be lower, but **no discounted number should be treated as
committed** until qualification is confirmed in writing.

### 3.2 Assessment against the four questions

| Question | Massive |
| --- | --- |
| **Q1 technical suitability** | **Meets on the evidence available.** Delayed trades/quotes plus history; adapter-shaped REST integration. Corporate-action semantics and exact as-of field semantics (R5, R6) must still be pinned during integration design. |
| **Q2 commercial/display entitlement** | **Addressable and explicitly productised** — the vendor separates customer-facing commercial/display use from individual plans. **Still PENDING written confirmation for Atlas's specific use.** |
| **Q3 full-market coverage** | **Meets, and is the differentiator** — the Full Market Delayed add-on is defined as every US exchange, which is what D4 requires. |
| **Q4 selection** | **NOT SELECTED.** Preferred, provisional. |

### 3.3 Why Massive is now preferred

Massive is the only evaluated vendor where **all three** required elements —
customer-facing display entitlement, full US market coverage, and 15-minute
delayed data — are available as **explicitly defined, priced products** rather
than as something Atlas must negotiate into existence or infer from silence.

### 3.4 Residual risk

Cost. At list price, $2,998/month is material for a pre-revenue v0.1 (R8). The
startup discount may reduce this but is **conditional on qualification** and
must not be assumed in planning. This is a Product Owner budget decision, not
an engineering one.

---

## 4. Twelve Data — evaluated, not selected

### 4.1 Official findings

5. **Twelve Data Venture — $499/month**, which includes **external display
   access**.
6. **Twelve Data's default US feed represents approximately 5% of total US
   market activity.** Full-market coverage requires **additional licensing and
   direct contact with Twelve Data**.
7. **Twelve Data Enterprise — $1,099/month**, with **external distribution
   market data**.

### 4.2 Assessment

| Question | Twelve Data |
| --- | --- |
| **Q1 technical suitability** | **Meets.** Clean documented REST API, broad instrument coverage, daily bars, delayed intraday. |
| **Q2 commercial/display entitlement** | **Meets in principle at a price** — Venture ($499/mo) includes external display access; Enterprise ($1,099/mo) includes external distribution. |
| **Q3 full-market coverage** | **Does not meet as sold.** A default feed at roughly **5% of total US market activity** is a volume sample, not the D4 universe. Full-market coverage is an **unpriced, contact-required** extension. |
| **Q4 selection** | Not selected. |

This is the clearest illustration of why Q2 and Q3 must be separated: Twelve
Data is **cheaper than Massive and entitled for display**, yet still fails D4
at its published tiers. A $499/month plan that can legally display ~5% of US
market activity does not let Atlas honestly claim US-market coverage.

**Standing as fallback:** genuine and strong **if** Twelve Data quotes
acceptable full-market licensing on contact, or **if** the Product Owner ever
narrows D4. Neither has happened. Pricing for full-market coverage is unknown
and must not be estimated.

---

## 5. Tiingo — evaluated, not selected

### 5.1 Official finding

8. **Tiingo supports commercial/display redistribution options**, but its
   **EOD + IEX redistribution does not satisfy Atlas's current D4 full-market
   requirement.**

### 5.2 Assessment

| Question | Tiingo |
| --- | --- |
| **Q1 technical suitability** | **Strong for daily/EOD history** with solid corporate-action adjustment (R4, R6); weak for 15-minute delayed full-market intraday (R2). |
| **Q2 commercial/display entitlement** | **Available** — commercial/display redistribution options exist. Tiingo passes Q2 where it is offered. |
| **Q3 full-market coverage** | **Does not meet.** EOD plus **IEX** is a single-venue intraday tape; IEX is a small share of US volume, so it is not the D4 universe. |
| **Q4 selection** | Not selected. |

**Standing as fallback:** the best-positioned candidate specifically for
**historical daily bars** if Atlas ever splits quotes and history across two
providers. The `MarketDataProvider` port permits this; it is **not proposed for
v0.1**. Tiingo is not a candidate for the delayed full-market quote feed.

---

## 6. Alpaca — evaluated, NOT suitable (previous preference withdrawn)

### 6.1 Official finding

9. **Alpaca is not suitable for Atlas's user-facing redistribution model.**

### 6.2 Assessment and correction

The previous revision of this document recorded Alpaca (delayed SIP) as the
preferred provisional vendor on the strength of its consolidated-tape
provenance — i.e. it was judged on **Q1 and Q3 while Q2 was left open**.

On Product Owner review, **Q2 is decisive and Alpaca fails it**: its market
data offering is not aligned with a product that redistributes/displays data to
its own end users. Technical quality does not compensate for an entitlement
model that does not fit Atlas.

| Question | Alpaca |
| --- | --- |
| **Q1 technical suitability** | Good — consolidated delayed feed, history, timestamps. |
| **Q2 commercial/display entitlement** | **Fails — not suitable for Atlas's user-facing redistribution model.** |
| **Q3 full-market coverage** | Consolidated feed available. |
| **Q4 selection** | **Not selected; no longer preferred.** |

Alpaca is therefore withdrawn as the preferred vendor and is **not** retained
as a fallback for user-facing display.

---

## 7. Comparison summary

| Vendor | Q1 technical | Q2 display entitlement | Q3 full US market | Indicative cost | Q4 status |
| --- | --- | --- | --- | --- | --- |
| **Massive** | Meets | **Explicitly productised; pending written confirmation** | **Meets** (Full Market Delayed add-on) | $2,499/mo + $499/mo add-on = **$2,998/mo** list; up to 50% first-year startup discount **subject to qualification** | **PREFERRED — PROVISIONAL / PENDING** |
| **Twelve Data** | Meets | Meets (Venture $499/mo external display; Enterprise $1,099/mo external distribution) | **Fails as sold** — default US feed ≈ **5%** of US market activity; full market needs extra licensing/contact | $499/mo or $1,099/mo; full-market cost **unknown** | Fallback, not selected |
| **Tiingo** | Strong for EOD/history only | Available | **Fails** — EOD + IEX only | Not the deciding factor | Fallback for **history only**, not selected |
| **Alpaca** | Good | **Not suitable for user-facing redistribution** | Consolidated available | — | **Not suitable; preference withdrawn** |

---

## 8. Licensing / display caveat — still the blocking issue

1. **An individual or non-commercial plan must never be used for Atlas
   user-facing data.** Individual entitlements cover the subscriber's own use.
   Atlas displaying data to its own users is a different activity under
   different terms. This is a hard rule, not a preference.
2. Massive's explicit separation of customer-facing commercial/display use from
   individual plans **reduces ambiguity but does not by itself constitute a
   grant to Atlas.**
3. Vendor status is therefore **PROVISIONAL / PENDING commercial
   confirmation**. It becomes final only when the vendor confirms **in
   writing**, for Atlas's intended use: customer-facing display/redistribution
   rights **and** broad/full US market coverage **and** 15-minute delayed data.
4. Until then: **no production Massive integration may be implemented** — no
   adapter, no credentials, no configuration surface implying one exists. No
   subscription has been purchased. Secrets are never committed regardless.
5. Fixture/fake providers remain development infrastructure and must continue
   to be labelled non-production data.

---

## 9. Recommendation

1. **Freshness: CLOSED.** v0.1 uses **15-minute delayed** market data.
2. **Coverage (D4): CLOSED.** All major-exchange US common stocks and ETFs.
3. **Preferred vendor: Massive**, on **Business + Full Market Delayed**, status
   **PROVISIONAL / PENDING commercial confirmation**. Not selected, not
   purchased, not implemented.
4. **Alpaca is withdrawn** as preferred and is not suitable for Atlas's
   user-facing redistribution model.
5. **Retain Twelve Data as the primary fallback**, contingent on obtaining
   full-market licensing (its published tiers cover ~5% of US market activity
   and fail D4 as sold), and **Tiingo as a history-only fallback**. Neither is
   selected.
6. **Do not begin Stage 13** or any production data wiring on the basis of this
   document. **Do not write production provider code.**

---

## 10. Remaining procurement actions

> **Primary question — for Massive:** can Atlas obtain, in writing,
> **customer-facing display/redistribution rights** for **15-minute delayed
> full US market** data (Business + Full Market Delayed), at what total cost,
> and under what attribution, caching, retention and redistribution
> constraints?

Sub-questions to resolve in the same exchange:

- Confirm that the plan is a **commercial/customer-facing** plan, explicitly
  not an individual plan.
- Confirm the **Full Market Delayed** add-on covers every US exchange at a
  ~15-minute delay for both trades and quotes.
- Does Atlas **qualify** for the advertised startup discount (up to 50%, first
  year), and what happens at renewal?
- Are separate exchange/SIP display agreements required, and who files them?
- What attribution and delay-labelling text is mandated?
- May quotes and bars be **cached and stored** in Atlas's own database, and for
  how long?
- Any restriction on **derived values** (e.g. portfolio market value computed
  from the quotes)?

> **Secondary question — for Twelve Data:** what is the cost and structure of
> full-US-market coverage with external display/distribution rights, given that
> the default US feed is ~5% of market activity? This determines whether the
> cheaper fallback is genuinely viable.

These are **product-owner / procurement** actions. Engineering is blocked on
them and does not own them.

---

## 11. Architectural consequence

1. The **`MarketDataProvider` port is unchanged and stays vendor-agnostic.** No
   vendor name enters the domain, the application services, or the API layer.
2. **`FixtureMarketDataProvider` remains** the default development provider and
   remains labelled non-production.
3. If and only if §10 is answered affirmatively **and** a Product Owner closes
   Q4, Massive is implemented as **one adapter behind the existing port** — an
   infrastructure-layer class alongside the fixture provider, selected by
   configuration, credentials from environment only.
4. Because the port isolates the vendor, this revision — which **changes the
   preferred vendor from Alpaca to Massive** — required **no code change at
   all**. That is the design working as intended, and it is the strongest
   available evidence that the provisional status carries no architectural debt.
5. Freshness handling (as-of, cadence, staleness) belongs to the existing
   market-data domain logic, not to the adapter, so the 15-minute delay
   decision is enforced consistently regardless of which vendor is eventually
   approved.
