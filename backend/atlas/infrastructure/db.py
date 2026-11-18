"""SQLAlchemy engine and connectivity helpers.

Domain modules must not import this module; application/API layers may.
Secrets (DATABASE_URL credentials) must never be returned in API responses.
"""

from __future__ import annotations

from collections.abc import Generator
from contextlib import contextmanager

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from atlas.config import Settings, get_settings

_engine: Engine | None = None
_session_factory: sessionmaker[Session] | None = None


def create_db_engine(settings: Settings | None = None) -> Engine:
    """Create a new SQLAlchemy engine from settings."""
    cfg = settings or get_settings()
    return create_engine(
        cfg.database_url,
        pool_pre_ping=True,
        future=True,
    )


def get_engine(settings: Settings | None = None) -> Engine:
    """Return process-wide engine (lazy singleton)."""
    global _engine, _session_factory
    if _engine is None:
        _engine = create_db_engine(settings)
        _session_factory = sessionmaker(bind=_engine, autoflush=False, autocommit=False)
    return _engine


def reset_engine() -> None:
    """Dispose and clear the process-wide engine (tests)."""
    global _engine, _session_factory
    if _engine is not None:
        _engine.dispose()
    _engine = None
    _session_factory = None


@contextmanager
def session_scope(settings: Settings | None = None) -> Generator[Session]:
    """Yield a short-lived DB session."""
    engine = get_engine(settings)
    factory = _session_factory
    if factory is None:
        factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def check_database_connectivity(settings: Settings | None = None) -> bool:
    """Return True if PostgreSQL accepts a simple connectivity probe."""
    engine = create_db_engine(settings)
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        return True
    except Exception:
        return False
    finally:
        engine.dispose()
