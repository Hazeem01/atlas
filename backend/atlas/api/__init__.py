"""HTTP interface layer (routers + request/response schemas)."""

from atlas.api.auth import router as auth_router
from atlas.api.evidence import router as evidence_router
from atlas.api.health import router as health_router
from atlas.api.instruments import router as instruments_router
from atlas.api.market_data import router as market_data_router
from atlas.api.notes import router as notes_router
from atlas.api.portfolio import router as portfolio_router
from atlas.api.research import router as research_router
from atlas.api.watchlist import router as watchlist_router

__all__ = [
    "auth_router",
    "evidence_router",
    "health_router",
    "instruments_router",
    "market_data_router",
    "notes_router",
    "portfolio_router",
    "research_router",
    "watchlist_router",
]
