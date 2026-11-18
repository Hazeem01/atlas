"""Remove verification-only residue from the local development database.

Stage 12.1 §3. Development tooling only — never run against a shared or
production database. No database contents are committed to the repository.

Scope. Only rows belonging to *throwaway verification accounts* are removed,
identified by an explicit email allowlist (``--email``) or by the
verification-run prefixes below. Legitimate development data is preserved:

- seeded fixture instruments (``instruments.instruments``) are never touched;
- market-data quotes and price history are never touched;
- any account not matching the allowlist/prefixes is never touched.

Deletion order matters. ``research_artifacts.user_id`` and
``evidence.generated_artifact_id`` are ``ON DELETE SET NULL`` (defect D-11), so
deleting a user first would silently orphan Evidence instead of removing it.
Children are therefore deleted explicitly, deepest first.

    python3 -m scripts.clean_dev_verification_residue            # dry run
    python3 -m scripts.clean_dev_verification_residue --apply
"""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection

from atlas.config import get_settings

#: Email prefixes minted by verification runs (browser smoke tests, manual
#: security checks, acceptance spot-checks). These are not product accounts.
VERIFICATION_EMAIL_PREFIXES: tuple[str, ...] = (
    "e2e-",
    "stage6-",
    "stage10-",
    "smoke-",
    "sec-",
    "ac3check",
)


def _verification_user_ids(connection: Connection, extra_emails: Sequence[str]) -> list[UUID]:
    rows = connection.execute(
        text("SELECT id, email FROM identity.users ORDER BY created_at")
    ).fetchall()
    selected: list[UUID] = []
    for user_id, email in rows:
        matches_prefix = any(email.startswith(prefix) for prefix in VERIFICATION_EMAIL_PREFIXES)
        if matches_prefix or email in extra_emails:
            selected.append(user_id)
            print(f"  residue account: {email}")
        else:
            print(f"  PRESERVED account (not verification residue): {email}")
    return selected


def _delete(connection: Connection, label: str, sql: str, params: dict[str, object]) -> int:
    result = connection.execute(text(sql), params)
    count = result.rowcount or 0
    print(f"  {label}: {count}")
    return count


def clean(connection: Connection, *, extra_emails: Sequence[str]) -> None:
    print("Accounts:")
    user_ids = _verification_user_ids(connection, extra_emails)
    if not user_ids:
        print("No verification residue found.")
        return

    params: dict[str, object] = {"ids": list(user_ids)}
    print("\nDeleting (deepest child first):")

    # Evidence and artifact links must go before the artifacts themselves,
    # otherwise SET NULL leaves unreachable orphan Evidence behind.
    _delete(
        connection,
        "research_artifact_evidence links",
        "DELETE FROM research.research_artifact_evidence WHERE research_artifact_id IN "
        "(SELECT id FROM research.research_artifacts WHERE user_id = ANY(:ids))",
        params,
    )
    _delete(
        connection,
        "evidence rows",
        "DELETE FROM evidence.evidence WHERE generated_artifact_id IN "
        "(SELECT id FROM research.research_artifacts WHERE user_id = ANY(:ids))",
        params,
    )
    _delete(
        connection,
        "queued jobs for those artifacts",
        "DELETE FROM jobs.jobs WHERE idempotency_key IN "
        "(SELECT 'research.generate:' || id FROM research.research_artifacts "
        "WHERE user_id = ANY(:ids))",
        params,
    )
    _delete(
        connection,
        "research artifacts",
        "DELETE FROM research.research_artifacts WHERE user_id = ANY(:ids)",
        params,
    )
    _delete(connection, "notes", "DELETE FROM notes.notes WHERE user_id = ANY(:ids)", params)
    _delete(
        connection,
        "watchlist items",
        "DELETE FROM watchlist.watchlist_items WHERE user_id = ANY(:ids)",
        params,
    )
    _delete(
        connection,
        "holdings",
        "DELETE FROM portfolio.holdings WHERE portfolio_id IN "
        "(SELECT id FROM portfolio.portfolios WHERE user_id = ANY(:ids))",
        params,
    )
    _delete(
        connection,
        "portfolios",
        "DELETE FROM portfolio.portfolios WHERE user_id = ANY(:ids)",
        params,
    )
    _delete(
        connection,
        "sessions",
        "DELETE FROM identity.sessions WHERE user_id = ANY(:ids)",
        params,
    )
    _delete(connection, "users", "DELETE FROM identity.users WHERE id = ANY(:ids)", params)

    # Orphan sweep: Evidence or artifacts already detached by a prior user
    # deletion (D-11) are verification residue too, and are unreachable.
    _delete(
        connection,
        "orphan evidence (no artifact)",
        "DELETE FROM evidence.evidence WHERE generated_artifact_id IS NULL",
        {},
    )
    _delete(
        connection,
        "orphan research artifacts (no owner)",
        "DELETE FROM research.research_artifacts WHERE user_id IS NULL",
        {},
    )
    _delete(
        connection,
        "orphan jobs (artifact gone)",
        "DELETE FROM jobs.jobs WHERE job_class = 'research.generate' AND NOT EXISTS "
        "(SELECT 1 FROM research.research_artifacts a "
        "WHERE 'research.generate:' || a.id = jobs.jobs.idempotency_key)",
        {},
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="commit; otherwise dry run")
    parser.add_argument(
        "--email",
        action="append",
        default=[],
        help="additional exact email to treat as verification residue",
    )
    args = parser.parse_args()

    engine = create_engine(get_settings().database_url, future=True)
    with engine.begin() as connection:
        clean(connection, extra_emails=args.email)
        if not args.apply:
            print("\nDRY RUN — rolling back. Re-run with --apply to commit.")
            connection.rollback()
        else:
            print("\nAPPLIED.")
    engine.dispose()


if __name__ == "__main__":
    main()
