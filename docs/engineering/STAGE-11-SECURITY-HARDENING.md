# Stage 11 — Security Hardening

**Status:** Implemented (2026-08-28)  
**Scope:** Harden authentication, session cookies, CSRF, authorization/IDOR,
input validation, API errors, rate limits, research/job/Evidence paths,
frontend secret surface, CORS, security headers, secrets/config, logging, and
dependency/deployment review for the existing Research Foundation.  
**Does not close:** D3, D4, D5–D10, D14, D17, D18 (and related open PRD §7
decisions).  
**Does not add:** Predictions, Decisions, Market Context, ML, alerts, paper
trading, broker integration, options, crypto, billing, or social features.

This document is an engineering security record for private beta — **not** a
legal policy, compliance certificate, or penetration-test report.

---

## 1. Threat model (v0.1 private beta)

| Asset | Threat | Primary controls | Residual |
| --- | --- | --- | --- |
| Credentials | Brute force / stuffing | Argon2id, generic login errors, auth rate limit | In-process limiter only; weak password policy |
| Session | Theft / fixation / CSRF | HttpOnly cookie, Secure outside local/test, SameSite=Lax, HMAC token hash, Origin/Referer CSRF fail-closed when cookie present, logout revoke | Absolute TTL (no idle timeout); concurrent sessions allowed |
| User data (portfolio, notes, watchlist, research, Evidence) | IDOR / cross-user read-write | Session principal only; repository ownership filters; generic 404 | Shared `user_id IS NULL` artifact path removed for user APIs |
| Research jobs | Abuse / DoS / forgery | Auth required; per-user generate rate limit; worker derives IDs from artifact row; unknown job class fails safe | In-process limits; single-replica assumption |
| LLM / vendor keys | Exfil of PII/cost basis | Server-only env; egress denylist before provider; D17 still open | Fixture provider only until D17 closed |
| Secrets | Git / client / log leak | `.env.example` placeholders; `SESSION_SECRET` fail-closed for staging/production; log redaction; no client secrets | No automated secret-scan CI yet |
| API surface | Recon / abuse | CORS locked to `WEB_ORIGIN`; OpenAPI disabled outside local/test; security headers; request size guard | HSTS depends on TLS termination |

Assumed trust boundary: browser Next.js origin (`WEB_ORIGIN`) ↔ FastAPI; Postgres
and worker are private to the deployment.

---

## 2. Authentication controls

- Routes: `POST /api/v1/auth/register|login|logout`, `GET /api/v1/auth/me`
- Passwords: Argon2id; never returned or logged
- Login failures: uniform `INVALID_CREDENTIALS` (no account enumeration)
- Register: `EMAIL_TAKEN` on conflict (intentional existing contract)
- Principal always from verified session cookie — never body/query/`X-User-Id`

## 3. Session security

- Raw token: `secrets.token_urlsafe(32)`; DB stores HMAC-SHA256 only
- Cookie `atlas_session`: HttpOnly, SameSite=Lax, path `/`, max-age = TTL
- `Secure` when `APP_ENV` ∉ `{local, test}`
- Expired / revoked / malformed tokens → `401 UNAUTHENTICATED`
- Login/register issue a new token (overwrites cookie → mitigates fixation)

## 4. CSRF

- Middleware: `CookieCsrfMiddleware` on unsafe methods
- Origin (preferred) or Referer must match `WEB_ORIGIN` when present
- **Stage 11 change:** if a session cookie is present and both Origin and
  Referer are missing → `403 CSRF_REJECTED` (fail closed)
- Unauthenticated mutations without a cookie may omit Origin (curl/register tooling)
- SameSite=Lax remains the primary browser mitigation

## 5. Authorization / IDOR protection

Ownership is exclusively `principal.user_id` for:

- Watchlist items
- Portfolio + holdings
- Notes
- Research artifacts / lenses
- Evidence (via owning artifact)

Cross-user access returns resource-not-found codes (`HOLDING_NOT_FOUND`,
`NOTE_NOT_FOUND`, `ARTIFACT_NOT_FOUND`, `EVIDENCE_NOT_FOUND`) without confirming
existence to the other party.

**Stage 11 change:** removed `OR user_id IS NULL` from user-facing research and
Evidence lookups (latent shared-artifact tenancy hole). Null-owner rows remain
schema-legal but are not exposed via authenticated user APIs.

## 6. Input validation

- Pydantic `extra=forbid` on auth, watchlist add, portfolio mutate, notes, research generate
- Notes: non-empty, max 8 000 chars (reject, do not truncate)
- Portfolio: Decimal quantity/cost; reject ≤0, NaN/Infinity, absurd magnitude / excess scale
- Horizons: SHORT | MEDIUM | LONG only
- Instrument keys: malformed / unknown / unsupported fail with stable not-found codes
- Malformed JSON → safe `VALIDATION` envelope (no field echo of secrets)

## 7. Database security

- SQLAlchemy ORM + bound parameters throughout
- Job claim SQL uses static fragments + bound `:now` / `:classes`
- Health probe: `SELECT 1` only
- No user-controlled dynamic table/column construction found
- Credentials via `DATABASE_URL` env only

## 8. API error handling

- Consistent `{ "error": { "code", "message", ... } }` envelope
- Validation handler does not echo submitted values
- Unhandled exceptions → `500 INTERNAL_ERROR` with logging; no stack traces to clients
- Worker persists reason codes only (no raw exception text in artifact validation_errors)

## 9. Rate limiting

In-process sliding windows (acceptable for single-replica v0.1; Redis deferred):

| Action | Default | Key |
| --- | --- | --- |
| Auth register/login | 20 / 900s | `action:client_ip` |
| Instrument search | 60 / 60s | `instrument_search:user_id` |
| Research generate | 10 / 60s | `research_generate:user_id` |

**Stage 11 change:** `TRUST_PROXY_HEADERS` defaults to `false` so clients cannot
bypass auth limits via spoofed `X-Forwarded-For`.

## 10. Research / job security

- Generate requires authentication + valid instrument + horizon
- Duplicate pending generation → `409 GENERATION_IN_PROGRESS`
- Worker: unknown `job_class` fails without retry; claim uses `FOR UPDATE SKIP LOCKED`
- Pipeline derives `instrument_id` / `horizon` from the artifact row (not payload)
- Failed jobs do not expose provider internals to clients

## 11. Evidence integrity

- No user-facing Evidence create/update/delete API
- Evidence created only by the research pipeline
- Read access gated by owning artifact `user_id`

## 12. Frontend security

- Notes / research bodies rendered as React text children — no `dangerouslySetInnerHTML`
- Session via httpOnly cookie + `credentials: "include"`
- No secrets in `localStorage` / `sessionStorage` / `NEXT_PUBLIC_*` (API origin only)
- Next.js security headers + CSP baseline (see §14); `poweredByHeader: false`

## 13. CORS

- `allow_origins=[WEB_ORIGIN]`, `allow_credentials=True`
- Explicit allow_headers (Accept, Content-Type, X-Request-ID, Origin, Referer)
- Disallowed origins do not receive ACAO reflection

## 14. Security headers

**API:** `X-Content-Type-Options`, `Referrer-Policy`, `X-Frame-Options: DENY`,
`Permissions-Policy`, restrictive CSP (`default-src 'none'`), HSTS when Secure cookies.

**Web (Next.js):** same baseline family + CSP allowing `'self'` scripts/styles,
`connect-src 'self' <API origin>`, `frame-ancestors 'none'`.

CSP exceptions: `'unsafe-inline'` styles (and scripts in development /
production Next inline needs). Documented as baseline hardening, not complete CSP
maturity.

## 15. Secrets / configuration

- `.env.example` has empty secret placeholders; local `SESSION_SECRET` fallback
  only when `APP_ENV` is local/test
- Staging/production **require** `SESSION_SECRET`
- OpenAPI `/docs`, `/redoc`, `/openapi.json` disabled outside local/test
- LLM / market-data keys server-only

## 16. Dependency review

- Python: FastAPI, Starlette, Pydantic, SQLAlchemy, Argon2, psycopg — no unused
  security-sensitive packages identified for removal
- npm: Next 15 / React 19 — no broad upgrades in this stage
- Residual: add periodic `pip-audit` / `npm audit` to CI as a follow-up (not
  blocking Stage 11)

## 17. Docker / deployment review

- Compose exposes Postgres `5433:5432` with development credentials — OK for local
- Production must not publish Postgres publicly; use platform networking + secrets
- No privileged containers; no Redis in v0.1 compose
- Railway redesign out of scope (Stage 13)

## 18. Logging review

- Request middleware logs method + path + request_id only
- `RedactingFilter` scrubs password / cookie / Authorization / API key / Argon2 patterns
- Do not log full authenticated request bodies or note bodies

## 19. Tests added

- `backend/tests/integration/test_stage11_security.py` — auth, CSRF, CORS, IDOR,
  validation, rate limits, research, Evidence, headers, config fail-closed
- `backend/tests/unit/test_stage11_security.py` — redaction, egress denylist, SESSION_SECRET
- `apps/web/lib/security.test.ts` — no `dangerouslySetInnerHTML`, no client secrets,
  cookie credentials

Existing Stage 0–10 suites remain required green.

## 20. Residual risks

1. In-process rate limits do not share state across API replicas
2. Absolute session TTL without idle timeout / rotation-on-privilege-change
3. Concurrent sessions per user remain allowed
4. Password policy is length-only
5. CSP still allows `'unsafe-inline'` for Next.js practicality
6. D17 third-party LLM handling remains open (egress denylist is a fallback)
7. No dedicated secret-scanning / dependency-audit CI job yet
8. Human security sign-off for private beta still required (checklist below)

## 21. Known limitations

- Not a substitute for external penetration testing
- Not SOC2 / ISO / legal advice
- Fixture market data and fixture research remain non-production (D3/D7)
- Distributed rate limiting and IdP (D9) remain deferred

### Human reviewer checklist (private beta)

- [ ] Confirm `SESSION_SECRET` set in staging/production
- [ ] Confirm `WEB_ORIGIN` matches the deployed web origin exactly
- [ ] Confirm Postgres is not publicly reachable in production
- [ ] Confirm `TRUST_PROXY_HEADERS` only enabled behind a stripping proxy
- [ ] Spot-check User A / User B isolation in the deployed environment
- [ ] Confirm LLM/vendor keys are host secrets only

---

## Files touched (summary)

Backend: CSRF, rate limits, security headers, request size, error handler, logging
redaction, settings, research ownership, Evidence ownership, research pipeline
egress + artifact-derived IDs, portfolio numeric guards, OpenAPI gating, CORS headers.

Frontend: `next.config.ts` security headers/CSP; `lib/security.test.ts`.

Docs: this file; `IMPLEMENTATION-PLAN-v0.1.md` Stage 11 status.
