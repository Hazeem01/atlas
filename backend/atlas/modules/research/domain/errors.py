"""Research domain errors (typed; map to API codes at the HTTP boundary)."""

from __future__ import annotations

from uuid import UUID


class GenerationInProgressError(Exception):
    """A PENDING research job already exists for this user/instrument/horizon."""

    def __init__(self, instrument_id: UUID, horizon: str) -> None:
        self.instrument_id = instrument_id
        self.horizon = horizon
        super().__init__(f"Research generation already in progress for {instrument_id} / {horizon}")


class ArtifactNotFoundError(Exception):
    """Research artifact missing or not visible to the principal."""

    def __init__(self, artifact_id: UUID) -> None:
        self.artifact_id = artifact_id
        super().__init__(f"Research artifact not found: {artifact_id}")


class ResearchProviderUnavailableError(Exception):
    """Research provider/corpus unavailable (maps to LLM_UNAVAILABLE / provider failure)."""

    def __init__(self, message: str = "Research provider unavailable.") -> None:
        self.message = message
        super().__init__(message)


class ResearchSourcesUnavailableError(Exception):
    """No allowable source material for the instrument (honest unavailable state)."""

    def __init__(self, symbol: str) -> None:
        self.symbol = symbol
        super().__init__(f"No research source material available for {symbol}")


class ResearchValidationError(Exception):
    """Generated research failed deterministic validation gates."""

    def __init__(self, reasons: list[str]) -> None:
        self.reasons = reasons
        super().__init__(f"Research validation failed: {'; '.join(reasons)}")
