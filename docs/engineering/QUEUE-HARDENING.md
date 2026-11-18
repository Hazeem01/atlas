# Queue Hardening

**Status:** Implemented (engineering foundation). No product decision closed.
**Date:** 2026-09-11
**Related:** `docs/engineering/SEC-STRUCTURED-DATA-FOUNDATION-ASSESSMENT.md` §E1 / step 1,
Stage 8 research/jobs, Tech Spec §17.

This document describes the hardened Postgres job queue. It does **not** authorise
SEC/EDGAR ingestion, Stage 13 market-data providers, migration `0003`, or new
product behaviour.

---

## Existing queue lifecycle

Table: `jobs.jobs` (created in migration `0002`). **No migration was required** for
this hardening — `status`, `attempts`, `available_at`, `locked_at`, and
`last_error` already exist.

| Status | Meaning |
| --- | --- |
| `PENDING` | Eligible when `available_at <= now` |
| `RUNNING` | Claimed by a worker; `locked_at` is the lease start |
| `SUCCEEDED` | Terminal success |
| `FAILED` | Terminal permanent failure (non-retryable) |
| `DEAD` | Terminal after retry budget exhausted |

There is **no** separate `RETRYABLE` status. A retryable failure returns the row to
`PENDING` with a future `available_at`.

### Claim

`PostgresJobQueue.claim_next`:

1. `SELECT … WHERE status='PENDING' AND available_at <= now … FOR UPDATE SKIP LOCKED LIMIT 1`
2. Sets `status=RUNNING`, `locked_at=now`, increments `attempts`

Two workers cannot own the same row: the row lock plus `SKIP LOCKED` hands the
job to exactly one transaction.

### Production worker lease durability

`atlas.worker.run_worker` calls `process_one(..., commit_lease=True)`:

1. `reclaim_expired_leases`
2. `claim_next`
3. **commit** (RUNNING lease is durable)
4. pipeline work
5. **commit** (terminal / retry transition)

Integration tests keep `commit_lease=False` so the outer rollback fixture stays
hermetic.

### Research transitions

| Path | Artifact | Job |
| --- | --- | --- |
| Success | PENDING → READY | PENDING → RUNNING → SUCCEEDED |
| Validation / temporal reject | PENDING → REJECTED | PENDING → RUNNING → SUCCEEDED |
| Permanent pipeline / unsupported class | PENDING → FAILED (when applicable) | PENDING → RUNNING → FAILED |
| Provider unavailable (retryable) | stays PENDING | RUNNING → PENDING (+ backoff) |
| Provider unavailable exhausted | PENDING → FAILED | RUNNING → DEAD |

Idempotent guard: if the artifact is already READY/REJECTED/FAILED, the job is
marked SUCCEEDED without writing Evidence again.

---

## Failure classes

| Class | Retry? | Job outcome | Notes |
| --- | --- | --- | --- |
| Provider / infrastructure (`provider_unavailable`) | Yes | PENDING with backoff, else DEAD | Artifact stays PENDING until terminal |
| Lease expiry (`lease_expired`) | Yes | Same retry policy as above | Crash / stuck RUNNING recovery |
| Domain validation / reject | No | Job SUCCEEDED after artifact REJECTED | Product-correct, not infrastructure |
| Unsupported `job_class`, missing artifact | No | FAILED | Permanent |
| Unknown `pipeline_error` | No | FAILED | Fail closed; avoid retry storms on bugs |

Raw exception text is never persisted. Only short reason codes go in
`last_error` / artifact `validation_errors`.

---

## Retry policy

Configured by `JobQueuePolicy` / settings:

- Delay after a failed attempt: `min(max, base * 2**(attempts-1))`
- No jitter (deterministic)
- `attempts` increments on **claim**, not on failure
- When `retry=True` and `attempts >= max_attempts` → `DEAD`
- When `retry=False` and under cap → `FAILED`

Defaults (local/test-safe, no secrets):

| Setting | Default |
| --- | --- |
| `JOB_RUNNING_LEASE_SECONDS` | `300` |
| `JOB_MAX_ATTEMPTS` | `3` |
| `JOB_RETRY_BACKOFF_BASE_SECONDS` | `2` |
| `JOB_RETRY_BACKOFF_MAX_SECONDS` | `60` |

---

## Lease / reaper semantics

`reclaim_expired_leases`:

- Selects `RUNNING` rows where `locked_at IS NULL` or `locked_at <= now - lease`
- Uses `FOR UPDATE SKIP LOCKED`
- Applies `mark_failed(..., error='lease_expired', retry=True)`
- Never deletes a job

A recovered job is therefore either retryable (`PENDING`) or terminal (`DEAD`).
Work is never silently dropped.

---

## Operational assumptions

- PostgreSQL remains the only queue (no Redis, Celery, Kafka, RabbitMQ).
- One modular-monolith worker process is sufficient for v0.1 research jobs.
- Long-running future ingestion must keep the durable-lease worker path.
- Outbound provider politeness is **not** solved here.

---

## Known limitations

1. Reaper is polled by the worker, not a separate scheduler process.
2. `pipeline_error` is non-retryable by design; refine classification later if needed.
3. Research still uses the fixture corpus/provider; no SEC or real market-data calls.
4. Global queue visibility means tests must scope by idempotency key / job id
   (see `tests/integration/job_helpers.py`).
5. Holding an open DB transaction for the entire job duration is avoided only when
   `commit_lease=True` (production worker).

---

## Tests

- Unit: `tests/unit/test_job_queue_policy.py` — backoff schedule, cap, zero base
- Integration: `tests/integration/test_queue_hardening.py` — success, permanent
  failure, retryable failure, exponential backoff, max attempts, reaper,
  lease→DEAD, fresh lease untouched, concurrent claim, no retry storm,
  research artifact/job consistency
