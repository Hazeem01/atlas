"""Unit tests for issuer confirmation and identifier vocabularies."""

from __future__ import annotations

import pytest
from atlas.modules.issuers.domain.confirmation import (
    CONFIRMATION_STATE_CONFIRMED,
    CONFIRMATION_STATE_PENDING,
    InvalidConfirmationStateError,
    require_confirmation_state,
)
from atlas.modules.issuers.domain.identifier_systems import (
    IDENTIFIER_SYSTEM_SEC_CIK,
    InvalidIssuerIdentifierSystemError,
    require_identifier_system,
)


def test_confirmation_vocabulary_accepts_pending_and_confirmed() -> None:
    assert require_confirmation_state(CONFIRMATION_STATE_PENDING) == "PENDING"
    assert require_confirmation_state(CONFIRMATION_STATE_CONFIRMED) == "CONFIRMED"


def test_confirmation_vocabulary_rejects_unknown() -> None:
    with pytest.raises(InvalidConfirmationStateError):
        require_confirmation_state("PROPOSED")


def test_identifier_system_accepts_sec_cik() -> None:
    assert require_identifier_system(IDENTIFIER_SYSTEM_SEC_CIK) == "SEC_CIK"


def test_identifier_system_rejects_unknown() -> None:
    with pytest.raises(InvalidIssuerIdentifierSystemError):
        require_identifier_system("TICKER")
