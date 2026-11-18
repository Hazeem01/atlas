"""Read-only inventory of the local development database (Stage 12.1 §3).

Development tooling only. Prints no password hashes and no note bodies.

    python3 -m scripts.inspect_dev_db
"""

from __future__ import annotations

from sqlalchemy import create_engine, text

from atlas.config import get_settings

QUERIES: tuple[tuple[str, str], ...] = (
    (
        "users",
        "SELECT id, email, created_at FROM identity.users ORDER BY created_at",
    ),
    (
        "jobs",
        "SELECT id, job_class, status, created_at, idempotency_key "
        "FROM jobs.jobs ORDER BY created_at",
    ),
    (
        "research_artifacts",
        "SELECT id, user_id, horizon, status, created_at FROM research.research_artifacts "
        "ORDER BY created_at",
    ),
    (
        "evidence",
        "SELECT id, source, source_type, generated_artifact_id, captured_at "
        "FROM evidence.evidence ORDER BY captured_at",
    ),
    ("holdings", "SELECT count(*) FROM portfolio.holdings"),
    ("watchlist_items", "SELECT count(*) FROM watchlist.watchlist_items"),
    ("notes", "SELECT count(*) FROM notes.notes"),
    ("instruments", "SELECT count(*) FROM instruments.instruments"),
    ("sessions", "SELECT count(*) FROM identity.sessions"),
)


def main() -> None:
    engine = create_engine(get_settings().database_url, future=True)
    with engine.connect() as connection:
        for label, sql in QUERIES:
            rows = connection.execute(text(sql)).fetchall()
            print(f"\n=== {label} ({len(rows)} row(s)) ===")
            for row in rows:
                print("  ", tuple(row))
    engine.dispose()


if __name__ == "__main__":
    main()
