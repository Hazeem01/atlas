"""PostgreSQL fixtures for Stage 2 persistence tests."""

from __future__ import annotations

from collections.abc import Generator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from atlas.config import clear_settings_cache, get_settings
from atlas.infrastructure.db import check_database_connectivity, reset_engine
from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

BACKEND_ROOT = Path(__file__).resolve().parents[2]


def postgres_available() -> bool:
    clear_settings_cache()
    reset_engine()
    try:
        return check_database_connectivity(get_settings())
    except Exception:
        return False


@pytest.fixture(scope="session")
def migrated_database_url() -> str:
    """Apply Alembic migrations on the configured database (idempotent)."""
    if not postgres_available():
        pytest.skip("PostgreSQL not reachable (start with: make db-up)")
    config = Config(str(BACKEND_ROOT / "alembic.ini"))
    command.upgrade(config, "head")
    return get_settings().database_url


@pytest.fixture
def db_engine(migrated_database_url: str) -> Generator[Engine]:
    engine = create_engine(migrated_database_url, future=True)
    try:
        yield engine
    finally:
        engine.dispose()


@pytest.fixture
def db_session(db_engine: Engine) -> Generator[Session]:
    """Session wrapped in a transaction that is rolled back after each test."""
    connection = db_engine.connect()
    transaction = connection.begin()
    session = Session(bind=connection, expire_on_commit=False)
    try:
        yield session
    finally:
        session.close()
        if transaction.is_active:
            transaction.rollback()
        connection.close()
