"""Unit tests for source_system vocabulary."""

from __future__ import annotations

import pytest
from atlas.modules.source_documents.domain.source_systems import (
    SOURCE_SYSTEM_SEC_EDGAR,
    InvalidSourceSystemError,
    require_source_system,
)


def test_source_system_accepts_sec_edgar() -> None:
    assert require_source_system(SOURCE_SYSTEM_SEC_EDGAR) == "SEC_EDGAR"


def test_source_system_rejects_unknown() -> None:
    with pytest.raises(InvalidSourceSystemError):
        require_source_system("TICKER")
