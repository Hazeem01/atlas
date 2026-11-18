"""FastAPI dependencies: DB session, auth service, current principal.

Authenticated identity always comes from the verified server-side session —
never from a client-supplied user_id.
"""

from __future__ import annotations

from collections.abc import Generator
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.orm import Session, sessionmaker

from atlas.api.errors import ApiError
from atlas.application.auth_service import AuthService
from atlas.application.instrument_service import InstrumentService
from atlas.application.market_data_service import MarketDataService
from atlas.application.notes_service import NotesService
from atlas.application.portfolio_service import PortfolioService
from atlas.application.research_service import ResearchService
from atlas.application.watchlist_service import WatchlistService
from atlas.config import Settings, get_settings
from atlas.infrastructure.db import get_engine
from atlas.infrastructure.evidence import SqlAlchemyEvidenceRepository
from atlas.infrastructure.identity import (
    Argon2PasswordHasher,
    EmailPasswordAuthProvider,
    SqlAlchemySessionTokenStore,
)
from atlas.infrastructure.instruments import SqlAlchemyInstrumentRepository
from atlas.infrastructure.jobs import PostgresJobQueue
from atlas.infrastructure.market_data import (
    FixtureMarketDataProvider,
    SqlAlchemyMarketDataStore,
    UnsupportedMarketDataProviderError,
    create_market_data_provider,
    get_fixture_provider,
)
from atlas.infrastructure.notes import SqlAlchemyNotesRepository
from atlas.infrastructure.portfolio import SqlAlchemyPortfolioRepository
from atlas.infrastructure.research import (
    FixtureResearchProvider,
    SqlAlchemyResearchRepository,
)
from atlas.infrastructure.watchlist import SqlAlchemyWatchlistRepository
from atlas.modules.identity.domain import AuthenticatedPrincipal
from atlas.modules.market_data.ports import MarketDataProvider

_password_hasher = Argon2PasswordHasher()
_fixture_research_provider = FixtureResearchProvider()


def get_db() -> Generator[Session]:
    """Yield a request-scoped SQLAlchemy session."""
    engine = get_engine()
    factory = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)
    session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def get_auth_service(
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> AuthService:
    """Build AuthService with the current D9 deferred password provider."""
    provider = EmailPasswordAuthProvider(
        db,
        _password_hasher,
        password_min_length=settings.password_min_length,
        password_max_length=settings.password_max_length,
    )
    sessions = SqlAlchemySessionTokenStore(
        db,
        session_secret=settings.resolved_session_secret,
        ttl_seconds=settings.session_ttl_seconds,
    )
    return AuthService(auth_provider=provider, sessions=sessions)


def get_instrument_service(
    db: Annotated[Session, Depends(get_db)],
) -> InstrumentService:
    return InstrumentService(SqlAlchemyInstrumentRepository(db))


def get_market_data_provider(
    settings: Annotated[Settings, Depends(get_settings)],
) -> MarketDataProvider:
    """Resolve market-data provider through the shared selection boundary.

    The API and the worker must agree on provider selection, so the decision
    lives in `infrastructure.market_data.factory`. Unknown names still fail
    closed with 503 rather than falling back to a vendor.
    """
    try:
        return create_market_data_provider(settings)
    except UnsupportedMarketDataProviderError as exc:
        raise ApiError(503, "PROVIDER_UNAVAILABLE", exc.safe_message) from exc


def get_market_data_service(
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    provider: Annotated[MarketDataProvider, Depends(get_market_data_provider)],
) -> MarketDataService:
    instruments = InstrumentService(SqlAlchemyInstrumentRepository(db))
    store = SqlAlchemyMarketDataStore(db)
    return MarketDataService(
        instruments,
        provider,
        store,
        persist=True,
        quote_cache_ttl_seconds=settings.market_data_quote_cache_ttl_seconds,
    )


def get_watchlist_service(
    db: Annotated[Session, Depends(get_db)],
    market_data: Annotated[MarketDataService, Depends(get_market_data_service)],
) -> WatchlistService:
    """Build WatchlistService. Identity is supplied per-call from the principal."""
    instruments = InstrumentService(SqlAlchemyInstrumentRepository(db))
    return WatchlistService(
        SqlAlchemyWatchlistRepository(db),
        instruments,
        market_data,
    )


def get_portfolio_service(
    db: Annotated[Session, Depends(get_db)],
    market_data: Annotated[MarketDataService, Depends(get_market_data_service)],
) -> PortfolioService:
    """Build PortfolioService. Identity is supplied per-call from the principal."""
    instruments = InstrumentService(SqlAlchemyInstrumentRepository(db))
    return PortfolioService(
        SqlAlchemyPortfolioRepository(db),
        instruments,
        market_data,
    )


def get_research_provider(
    settings: Annotated[Settings, Depends(get_settings)],
) -> FixtureResearchProvider:
    """Resolve research provider.

    D7/D17 remain open. Only the fixture adapter is wired in Stage 8.
    `LLM_PROVIDER=fake` (default) selects the development research fixture.
    """
    name = settings.llm_provider.strip().lower()
    if name in {"fake", "fixture", "fixture-dev"}:
        return _fixture_research_provider
    msg = (
        f"Unsupported LLM_PROVIDER={settings.llm_provider!r}. "
        "Stage 8 supports only fake/fixture while D7/D17 remain open."
    )
    raise ApiError(503, "LLM_UNAVAILABLE", msg)


def get_research_service(
    db: Annotated[Session, Depends(get_db)],
    provider: Annotated[FixtureResearchProvider, Depends(get_research_provider)],
) -> ResearchService:
    """Build ResearchService. Identity is supplied per-call from the principal."""
    instruments = InstrumentService(SqlAlchemyInstrumentRepository(db))
    return ResearchService(
        repository=SqlAlchemyResearchRepository(db),
        evidence=SqlAlchemyEvidenceRepository(db),
        instruments=instruments,
        jobs=PostgresJobQueue(db),
        provider=provider,
    )


def get_notes_service(
    db: Annotated[Session, Depends(get_db)],
) -> NotesService:
    """Build NotesService. Identity is supplied per-call from the principal."""
    instruments = InstrumentService(SqlAlchemyInstrumentRepository(db))
    return NotesService(
        SqlAlchemyNotesRepository(db),
        instruments,
    )


def raw_session_token(request: Request, settings: Settings) -> str | None:
    return request.cookies.get(settings.session_cookie_name)


def get_current_principal(
    request: Request,
    auth: Annotated[AuthService, Depends(get_auth_service)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> AuthenticatedPrincipal:
    """Require a valid session. Use on authenticated routes and ownership checks."""
    principal = auth.resolve_principal(raw_session_token(request, settings))
    if principal is None:
        raise ApiError(401, "UNAUTHENTICATED", "Authentication required.")
    return principal


def get_optional_principal(
    request: Request,
    auth: Annotated[AuthService, Depends(get_auth_service)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> AuthenticatedPrincipal | None:
    return auth.resolve_principal(raw_session_token(request, settings))


def get_fixture_provider_for_tests() -> FixtureMarketDataProvider:
    """Test-only accessor for the process-wide fixture provider."""
    return get_fixture_provider()


def get_fixture_research_provider_for_tests() -> FixtureResearchProvider:
    """Test-only accessor for the process-wide fixture research provider."""
    return _fixture_research_provider
