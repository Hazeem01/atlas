"""Configuration and database connectivity unit tests."""

from unittest.mock import MagicMock, patch

import pytest
from atlas.config import Settings, clear_settings_cache, get_settings
from atlas.infrastructure.db import check_database_connectivity, create_db_engine, reset_engine
from pydantic import ValidationError
from sqlalchemy.exc import OperationalError


@pytest.fixture(autouse=True)
def _reset_settings_and_engine() -> None:
    clear_settings_cache()
    reset_engine()
    yield
    clear_settings_cache()
    reset_engine()


def test_settings_load_defaults() -> None:
    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        APP_ENV="local",
        DATABASE_URL="postgresql+psycopg://atlas:atlas@localhost:5433/atlas",
    )
    assert settings.app_env == "local"
    assert settings.web_origin == "http://localhost:3000"
    assert "atlas" in settings.database_url
    assert settings.market_data_provider == "fake"


def test_settings_reject_empty_database_url() -> None:
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,  # type: ignore[call-arg]
            DATABASE_URL="   ",
        )


def test_settings_normalize_log_level() -> None:
    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        LOG_LEVEL="debug",
        DATABASE_URL="postgresql+psycopg://atlas:atlas@localhost:5433/atlas",
    )
    assert settings.log_level == "DEBUG"


def test_get_settings_reads_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(
        "DATABASE_URL",
        "postgresql+psycopg://user:secret@dbhost:5432/atlas",
    )
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("WEB_ORIGIN", "http://localhost:3001")
    clear_settings_cache()
    settings = get_settings()
    assert settings.app_env == "test"
    assert settings.web_origin == "http://localhost:3001"
    assert settings.database_url.endswith("/atlas")
    # Credentials remain in settings object only — never assert they appear in logs/responses here.


def test_create_db_engine_uses_settings() -> None:
    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        DATABASE_URL="postgresql+psycopg://atlas:atlas@localhost:5433/atlas",
    )
    engine = create_db_engine(settings)
    try:
        assert engine.url.drivername.startswith("postgresql")
        # Password must not leak via str(engine) in ordinary usage; URL may embed it —
        # API responses are the boundary we protect (covered in health tests).
        assert engine.url.database == "atlas"
    finally:
        engine.dispose()


def test_check_database_connectivity_true() -> None:
    mock_conn = MagicMock()
    mock_engine = MagicMock()
    mock_engine.connect.return_value.__enter__.return_value = mock_conn
    mock_engine.connect.return_value.__exit__.return_value = None

    with patch("atlas.infrastructure.db.create_db_engine", return_value=mock_engine):
        assert check_database_connectivity() is True
    mock_conn.execute.assert_called_once()
    mock_engine.dispose.assert_called_once()


def test_check_database_connectivity_false_on_error() -> None:
    mock_engine = MagicMock()
    mock_engine.connect.side_effect = OperationalError("select", {}, Exception("down"))

    with patch("atlas.infrastructure.db.create_db_engine", return_value=mock_engine):
        assert check_database_connectivity() is False
    mock_engine.dispose.assert_called_once()
