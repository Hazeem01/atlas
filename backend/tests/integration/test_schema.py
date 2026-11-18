"""Schema presence, exclusions, and upgrade-from-empty-database tests."""

from __future__ import annotations

from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from atlas.config import clear_settings_cache
from atlas.infrastructure.db import reset_engine
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.engine.url import make_url

BACKEND_ROOT = Path(__file__).resolve().parents[2]
HEAD_REVISION = "0005_source_documents"
TEST_DATABASE_NAME = "atlas_stage2_migtest"

REQUIRED_TABLES = {
    ("identity", "users"),
    ("identity", "sessions"),
    ("instruments", "instruments"),
    ("instruments", "issuers"),
    ("instruments", "issuer_identifiers"),
    ("instruments", "issuer_instrument_links"),
    ("portfolio", "portfolios"),
    ("portfolio", "holdings"),
    ("watchlist", "watchlist_items"),
    ("market_data", "market_quotes"),
    ("market_data", "market_price_history"),
    ("evidence", "evidence"),
    ("research", "research_artifacts"),
    ("research", "research_artifact_evidence"),
    ("research", "source_documents"),
    ("notes", "notes"),
    ("jobs", "jobs"),
}

EXCLUDED_TABLE_NAMES = {
    "predictions",
    "prediction",
    "decisions",
    "decision",
    "market_context",
    "context_snapshots",
    "orders",
    "fills",
    "broker_accounts",
    "broker_credentials",
    "alerts",
    "cash_ledger",
    "tax_lots",
}


def _listed_tables(conn: Connection) -> set[tuple[str, str]]:
    rows = conn.execute(
        text(
            """
            SELECT table_schema, table_name
            FROM information_schema.tables
            WHERE table_type = 'BASE TABLE'
              AND table_schema NOT IN ('pg_catalog', 'information_schema')
            """
        )
    )
    return {(row[0], row[1]) for row in rows}


def test_required_tables_exist_after_upgrade(db_engine: Engine) -> None:
    with db_engine.connect() as conn:
        tables = _listed_tables(conn)
    assert tables >= REQUIRED_TABLES


def test_excluded_product_tables_are_absent(db_engine: Engine) -> None:
    with db_engine.connect() as conn:
        names = {name for _schema, name in _listed_tables(conn)}
    assert names.isdisjoint(EXCLUDED_TABLE_NAMES)


def test_instrument_type_is_open_text_not_enum(db_engine: Engine) -> None:
    """Future OPTION/CRYPTO classes must not require replacing the identity model."""
    with db_engine.connect() as conn:
        data_type = conn.execute(
            text(
                """
                SELECT data_type
                FROM information_schema.columns
                WHERE table_schema = 'instruments'
                  AND table_name = 'instruments'
                  AND column_name = 'instrument_type'
                """
            )
        ).scalar_one()
        enum_count = conn.execute(
            text(
                """
                SELECT count(*)
                FROM pg_type t
                JOIN pg_enum e ON e.enumtypid = t.oid
                WHERE t.typname ILIKE '%instrument_type%'
                """
            )
        ).scalar_one()
    assert data_type == "text"
    assert enum_count == 0


def test_holdings_have_no_short_side_column(db_engine: Engine) -> None:
    with db_engine.connect() as conn:
        columns = set(
            conn.execute(
                text(
                    """
                    SELECT column_name
                    FROM information_schema.columns
                    WHERE table_schema = 'portfolio' AND table_name = 'holdings'
                    """
                )
            ).scalars()
        )
    assert "side" not in columns
    assert "is_short" not in columns
    assert "position_side" not in columns


def test_alembic_upgrade_from_empty_database(
    migrated_database_url: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    url = make_url(migrated_database_url)
    admin_url = url.set(database=url.database).render_as_string(hide_password=False)
    test_url = url.set(database=TEST_DATABASE_NAME).render_as_string(hide_password=False)

    admin_engine = create_engine(admin_url, isolation_level="AUTOCOMMIT", future=True)
    try:
        with admin_engine.connect() as conn:
            conn.execute(text(f"DROP DATABASE IF EXISTS {TEST_DATABASE_NAME} WITH (FORCE)"))
            conn.execute(text(f"CREATE DATABASE {TEST_DATABASE_NAME}"))
    finally:
        admin_engine.dispose()

    monkeypatch.setenv("DATABASE_URL", test_url)
    clear_settings_cache()
    reset_engine()

    try:
        config = Config(str(BACKEND_ROOT / "alembic.ini"))
        command.upgrade(config, "head")

        engine = create_engine(test_url, future=True)
        try:
            with engine.connect() as conn:
                version = conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
                assert version == HEAD_REVISION
                tables = _listed_tables(conn)
                assert tables >= REQUIRED_TABLES
                names = {name for _schema, name in tables}
                assert names.isdisjoint(EXCLUDED_TABLE_NAMES)
        finally:
            engine.dispose()
    finally:
        clear_settings_cache()
        reset_engine()
        cleanup = create_engine(admin_url, isolation_level="AUTOCOMMIT", future=True)
        try:
            with cleanup.connect() as conn:
                conn.execute(text(f"DROP DATABASE IF EXISTS {TEST_DATABASE_NAME} WITH (FORCE)"))
        finally:
            cleanup.dispose()
        monkeypatch.delenv("DATABASE_URL", raising=False)
        clear_settings_cache()
        reset_engine()
