"""SQLAlchemy models for the v0.1 Research Foundation schema.

Importing this package registers all tables on Base.metadata for Alembic.
"""

from atlas.infrastructure.persistence.models.evidence import Evidence
from atlas.infrastructure.persistence.models.identity import AuthSession, User
from atlas.infrastructure.persistence.models.instruments import Instrument
from atlas.infrastructure.persistence.models.issuers import (
    Issuer,
    IssuerIdentifier,
    IssuerInstrumentLink,
)
from atlas.infrastructure.persistence.models.jobs import Job
from atlas.infrastructure.persistence.models.market_data import MarketPriceHistory, MarketQuote
from atlas.infrastructure.persistence.models.notes import Note
from atlas.infrastructure.persistence.models.portfolio import Holding, Portfolio
from atlas.infrastructure.persistence.models.research import (
    ResearchArtifact,
    ResearchArtifactEvidence,
)
from atlas.infrastructure.persistence.models.source_documents import SourceDocument
from atlas.infrastructure.persistence.models.watchlist import WatchlistItem

__all__ = [
    "AuthSession",
    "Evidence",
    "Holding",
    "Instrument",
    "Issuer",
    "IssuerIdentifier",
    "IssuerInstrumentLink",
    "Job",
    "MarketPriceHistory",
    "MarketQuote",
    "Note",
    "Portfolio",
    "ResearchArtifact",
    "ResearchArtifactEvidence",
    "SourceDocument",
    "User",
    "WatchlistItem",
]
