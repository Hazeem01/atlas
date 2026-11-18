"""Integration checks against local PostgreSQL (docker compose).

Skipped automatically when the database is unreachable so unit CI without
Postgres still passes. With Compose up (or CI service), these exercise the
real connectivity and Alembic upgrade path.
"""

from __future__ import annotations

from pathlib import Path

from alembic import command
from alembic.config import Config
from atlas.config import get_settings
from atlas.infrastructure.db import check_database_connectivity
from atlas.main import create_app
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

BACKEND_ROOT = Path(__file__).resolve().parents[2]
HEAD_REVISION = "0005_source_documents"


def test_database_connectivity_live(migrated_database_url: str) -> None:
    del migrated_database_url
    assert check_database_connectivity(get_settings()) is True


def test_ready_endpoint_live(migrated_database_url: str) -> None:
    del migrated_database_url
    client = TestClient(create_app())
    response = client.get("/ready")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["database"] == "up"
    assert "postgresql" not in str(body).lower()
    assert "@" not in str(body)


def test_alembic_upgrade_head_live(migrated_database_url: str) -> None:
    config = Config(str(BACKEND_ROOT / "alembic.ini"))
    command.upgrade(config, "head")

    engine = create_engine(migrated_database_url)
    try:
        with engine.connect() as conn:
            row = conn.execute(text("SELECT version_num FROM alembic_version")).one()
            assert row[0] == HEAD_REVISION
    finally:
        engine.dispose()
