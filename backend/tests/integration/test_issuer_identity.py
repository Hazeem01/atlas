"""Issuer identity boundary — schema, repository, and integrity tests.

No SEC/EDGAR network calls. No public issuer API. Additive schema only.
"""

from __future__ import annotations

from uuid import uuid4

import pytest
from atlas.infrastructure.issuers import SqlAlchemyIssuerRepository
from atlas.infrastructure.persistence.models import (
    Holding,
    Instrument,
    Issuer,
    IssuerIdentifier,
    IssuerInstrumentLink,
    WatchlistItem,
)
from atlas.modules.instruments.domain.instrument_type import INSTRUMENT_TYPE_EQUITY
from atlas.modules.issuers.domain.confirmation import (
    CONFIRMATION_STATE_CONFIRMED,
    CONFIRMATION_STATE_PENDING,
    InvalidConfirmationStateError,
)
from atlas.modules.issuers.domain.errors import (
    DuplicateIssuerIdentifierError,
    DuplicateIssuerInstrumentLinkError,
)
from atlas.modules.issuers.domain.identifier_systems import (
    IDENTIFIER_SYSTEM_SEC_CIK,
    InvalidIssuerIdentifierSystemError,
)
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from tests.integration.factories import (
    create_holding,
    create_instrument,
    create_portfolio,
    create_user,
    create_watchlist_item,
)


def _assert_constraint(exc: IntegrityError, name: str) -> None:
    detail = str(exc.orig) if exc.orig is not None else str(exc)
    assert name in detail, detail


def test_create_issuer_assigns_atlas_uuid(db_session: Session) -> None:
    repo = SqlAlchemyIssuerRepository(db_session)
    issuer = repo.create_issuer(name="Example Corp")
    assert issuer.id is not None
    assert issuer.name == "Example Corp"
    loaded = repo.get_by_id(issuer.id)
    assert loaded is not None
    assert loaded.id == issuer.id


def test_issuer_primary_key_is_uuid_not_cik_or_ticker(db_engine) -> None:
    with db_engine.connect() as conn:
        columns = {
            row[0]: row[1]
            for row in conn.execute(
                text(
                    """
                    SELECT column_name, data_type
                    FROM information_schema.columns
                    WHERE table_schema = 'instruments' AND table_name = 'issuers'
                    """
                )
            )
        }
        pk_cols = list(
            conn.execute(
                text(
                    """
                    SELECT a.attname
                    FROM pg_index i
                    JOIN pg_attribute a ON a.attrelid = i.indrelid AND a.attnum = ANY(i.indkey)
                    JOIN pg_class c ON c.oid = i.indrelid
                    JOIN pg_namespace n ON n.oid = c.relnamespace
                    WHERE n.nspname = 'instruments'
                      AND c.relname = 'issuers'
                      AND i.indisprimary
                    """
                )
            ).scalars()
        )
    assert pk_cols == ["id"]
    assert columns["id"] == "uuid"
    assert "cik" not in columns
    assert "symbol" not in columns
    assert "ticker" not in columns


def test_sec_cik_is_external_identifier_and_unique(db_session: Session) -> None:
    repo = SqlAlchemyIssuerRepository(db_session)
    issuer = repo.create_issuer(name="CIK Holder")
    record = repo.add_identifier(
        issuer_id=issuer.id,
        id_system=IDENTIFIER_SYSTEM_SEC_CIK,
        id_value="0000320193",
    )
    assert record.id_system == IDENTIFIER_SYSTEM_SEC_CIK
    assert record.id_value == "0000320193"

    other = repo.create_issuer(name="Other")
    with pytest.raises(DuplicateIssuerIdentifierError):
        repo.add_identifier(
            issuer_id=other.id,
            id_system=IDENTIFIER_SYSTEM_SEC_CIK,
            id_value="0000320193",
        )


def test_issuer_may_have_only_one_identifier_per_system(db_session: Session) -> None:
    repo = SqlAlchemyIssuerRepository(db_session)
    issuer = repo.create_issuer(name="Single CIK")
    repo.add_identifier(
        issuer_id=issuer.id,
        id_system=IDENTIFIER_SYSTEM_SEC_CIK,
        id_value="0000789019",
    )
    with pytest.raises(DuplicateIssuerIdentifierError):
        repo.add_identifier(
            issuer_id=issuer.id,
            id_system=IDENTIFIER_SYSTEM_SEC_CIK,
            id_value="0001652044",
        )


def test_db_rejects_blank_cik_value(db_session: Session) -> None:
    issuer = Issuer(name="Blank CIK Probe")
    db_session.add(issuer)
    db_session.flush()
    with pytest.raises(IntegrityError) as exc_info, db_session.begin_nested():
        db_session.add(
            IssuerIdentifier(
                issuer_id=issuer.id,
                id_system=IDENTIFIER_SYSTEM_SEC_CIK,
                id_value="   ",
            )
        )
        db_session.flush()
    _assert_constraint(exc_info.value, "ck_issuer_identifiers_id_value_not_blank")


def test_db_rejects_unknown_identifier_system(db_session: Session) -> None:
    issuer = Issuer(name="System Probe")
    db_session.add(issuer)
    db_session.flush()
    with pytest.raises(IntegrityError) as exc_info, db_session.begin_nested():
        db_session.add(
            IssuerIdentifier(
                issuer_id=issuer.id,
                id_system="LEI",
                id_value="5493001KJTIIGC8Y1R12",
            )
        )
        db_session.flush()
    _assert_constraint(exc_info.value, "ck_issuer_identifiers_id_system_vocabulary")


def test_repository_rejects_unknown_identifier_system(db_session: Session) -> None:
    repo = SqlAlchemyIssuerRepository(db_session)
    issuer = repo.create_issuer(name="App System Probe")
    with pytest.raises(InvalidIssuerIdentifierSystemError):
        repo.add_identifier(issuer_id=issuer.id, id_system="LEI", id_value="x")


def test_link_instrument_defaults_to_pending(db_session: Session) -> None:
    repo = SqlAlchemyIssuerRepository(db_session)
    issuer = repo.create_issuer(name="Pending Link Co")
    instrument = create_instrument(
        db_session,
        symbol=f"PL{uuid4().hex[:4].upper()}",
        instrument_type=INSTRUMENT_TYPE_EQUITY,
    )
    link = repo.link_instrument(issuer_id=issuer.id, instrument_id=instrument.id)
    assert link.confirmation_state == CONFIRMATION_STATE_PENDING
    assert repo.list_confirmed_issuers_for_instrument(instrument.id) == []


def test_confirmed_link_is_authoritative_mapping(db_session: Session) -> None:
    repo = SqlAlchemyIssuerRepository(db_session)
    issuer = repo.create_issuer(name="Confirmed Co")
    instrument = create_instrument(
        db_session,
        symbol=f"CF{uuid4().hex[:4].upper()}",
        instrument_type=INSTRUMENT_TYPE_EQUITY,
    )
    repo.link_instrument(issuer_id=issuer.id, instrument_id=instrument.id)
    confirmed = repo.confirm_link(issuer_id=issuer.id, instrument_id=instrument.id)
    assert confirmed.confirmation_state == CONFIRMATION_STATE_CONFIRMED
    issuers = repo.list_confirmed_issuers_for_instrument(instrument.id)
    assert [row.id for row in issuers] == [issuer.id]


def test_one_issuer_multiple_instruments(db_session: Session) -> None:
    repo = SqlAlchemyIssuerRepository(db_session)
    issuer = repo.create_issuer(name="Multi Class Co")
    common = create_instrument(
        db_session,
        symbol=f"MC{uuid4().hex[:4].upper()}",
        instrument_type=INSTRUMENT_TYPE_EQUITY,
        name="Multi Class Common",
    )
    preferred = create_instrument(
        db_session,
        symbol=f"MP{uuid4().hex[:4].upper()}",
        instrument_type=INSTRUMENT_TYPE_EQUITY,
        name="Multi Class Preferred",
    )
    repo.link_instrument(
        issuer_id=issuer.id,
        instrument_id=common.id,
        confirmation_state=CONFIRMATION_STATE_CONFIRMED,
    )
    repo.link_instrument(
        issuer_id=issuer.id,
        instrument_id=preferred.id,
        confirmation_state=CONFIRMATION_STATE_CONFIRMED,
    )
    links = repo.list_links_for_issuer(issuer.id, confirmed_only=True)
    assert {link.instrument_id for link in links} == {common.id, preferred.id}


def test_duplicate_link_rejected(db_session: Session) -> None:
    repo = SqlAlchemyIssuerRepository(db_session)
    issuer = repo.create_issuer(name="Dup Link Co")
    instrument = create_instrument(
        db_session,
        symbol=f"DL{uuid4().hex[:4].upper()}",
        instrument_type=INSTRUMENT_TYPE_EQUITY,
    )
    repo.link_instrument(issuer_id=issuer.id, instrument_id=instrument.id)
    with pytest.raises(DuplicateIssuerInstrumentLinkError):
        repo.link_instrument(issuer_id=issuer.id, instrument_id=instrument.id)


def test_db_rejects_invalid_confirmation_state(db_session: Session) -> None:
    issuer = Issuer(name="Bad State Co")
    db_session.add(issuer)
    db_session.flush()
    instrument = create_instrument(
        db_session,
        symbol=f"BS{uuid4().hex[:4].upper()}",
        instrument_type=INSTRUMENT_TYPE_EQUITY,
    )
    with pytest.raises(IntegrityError) as exc_info, db_session.begin_nested():
        db_session.add(
            IssuerInstrumentLink(
                issuer_id=issuer.id,
                instrument_id=instrument.id,
                confirmation_state="PROPOSED",
            )
        )
        db_session.flush()
    _assert_constraint(exc_info.value, "ck_issuer_instrument_links_confirmation_state_vocabulary")


def test_repository_rejects_invalid_confirmation_state(db_session: Session) -> None:
    repo = SqlAlchemyIssuerRepository(db_session)
    issuer = repo.create_issuer(name="App Bad State")
    instrument = create_instrument(
        db_session,
        symbol=f"AB{uuid4().hex[:4].upper()}",
        instrument_type=INSTRUMENT_TYPE_EQUITY,
    )
    with pytest.raises(InvalidConfirmationStateError):
        repo.link_instrument(
            issuer_id=issuer.id,
            instrument_id=instrument.id,
            confirmation_state="GUESS",
        )


def test_fk_rejects_unknown_instrument(db_session: Session) -> None:
    issuer = Issuer(name="FK Probe")
    db_session.add(issuer)
    db_session.flush()
    with pytest.raises(IntegrityError) as exc_info, db_session.begin_nested():
        db_session.add(
            IssuerInstrumentLink(
                issuer_id=issuer.id,
                instrument_id=uuid4(),
                confirmation_state=CONFIRMATION_STATE_PENDING,
            )
        )
        db_session.flush()
    _assert_constraint(exc_info.value, "fk_issuer_instrument_links_instrument_id_instruments")


def test_instrument_delete_restricted_when_linked(db_session: Session) -> None:
    repo = SqlAlchemyIssuerRepository(db_session)
    issuer = repo.create_issuer(name="Restrict Delete Co")
    instrument = create_instrument(
        db_session,
        symbol=f"RD{uuid4().hex[:4].upper()}",
        instrument_type=INSTRUMENT_TYPE_EQUITY,
    )
    repo.link_instrument(issuer_id=issuer.id, instrument_id=instrument.id)
    with pytest.raises(IntegrityError) as exc_info, db_session.begin_nested():
        db_session.delete(instrument)
        db_session.flush()
    _assert_constraint(exc_info.value, "fk_issuer_instrument_links_instrument_id_instruments")


def test_pending_link_excluded_from_confirmed_issuer_lookup(db_session: Session) -> None:
    repo = SqlAlchemyIssuerRepository(db_session)
    issuer = repo.create_issuer(name="Pending Only")
    instrument = create_instrument(
        db_session,
        symbol=f"PO{uuid4().hex[:4].upper()}",
        instrument_type=INSTRUMENT_TYPE_EQUITY,
    )
    repo.link_instrument(issuer_id=issuer.id, instrument_id=instrument.id)
    assert repo.list_confirmed_issuers_for_instrument(instrument.id) == []
    all_links = repo.list_links_for_issuer(issuer.id)
    assert len(all_links) == 1
    assert all_links[0].confirmation_state == CONFIRMATION_STATE_PENDING


def test_linking_does_not_rewrite_instrument_holdings_or_watchlist(
    db_session: Session,
) -> None:
    """Historical integrity: issuer work must not mutate existing instrument rows."""
    user = create_user(db_session)
    instrument = create_instrument(
        db_session,
        symbol=f"HI{uuid4().hex[:4].upper()}",
        instrument_type=INSTRUMENT_TYPE_EQUITY,
        name="Historical Integrity Inc",
    )
    instrument_id = instrument.id
    symbol = instrument.symbol
    portfolio = create_portfolio(db_session, user)
    holding = create_holding(db_session, portfolio, instrument)
    watch = create_watchlist_item(db_session, user, instrument)

    repo = SqlAlchemyIssuerRepository(db_session)
    issuer = repo.create_issuer(name="Historical Integrity Inc")
    repo.add_identifier(
        issuer_id=issuer.id,
        id_system=IDENTIFIER_SYSTEM_SEC_CIK,
        id_value="0000998877",
    )
    repo.link_instrument(
        issuer_id=issuer.id,
        instrument_id=instrument_id,
        confirmation_state=CONFIRMATION_STATE_CONFIRMED,
    )

    reloaded = db_session.get(Instrument, instrument_id)
    assert reloaded is not None
    assert reloaded.id == instrument_id
    assert reloaded.symbol == symbol
    assert reloaded.name == "Historical Integrity Inc"

    assert db_session.get(Holding, holding.id) is not None
    assert db_session.get(WatchlistItem, watch.id) is not None
    holdings = list(
        db_session.execute(select(Holding).where(Holding.instrument_id == instrument_id))
        .scalars()
        .all()
    )
    assert len(holdings) == 1
    assert holdings[0].id == holding.id


def test_issuer_tables_have_no_user_ownership_column(db_engine) -> None:
    """Issuers are corpus identity, not user-owned — no silent authz surface."""
    with db_engine.connect() as conn:
        for table in ("issuers", "issuer_identifiers", "issuer_instrument_links"):
            columns = set(
                conn.execute(
                    text(
                        """
                        SELECT column_name
                        FROM information_schema.columns
                        WHERE table_schema = 'instruments' AND table_name = :table
                        """
                    ),
                    {"table": table},
                ).scalars()
            )
            assert "user_id" not in columns


def test_issuer_identity_tables_present(db_engine) -> None:
    with db_engine.connect() as conn:
        tables = {
            (row[0], row[1])
            for row in conn.execute(
                text(
                    """
                    SELECT table_schema, table_name
                    FROM information_schema.tables
                    WHERE table_schema = 'instruments'
                      AND table_name IN (
                        'issuers', 'issuer_identifiers', 'issuer_instrument_links'
                      )
                    """
                )
            )
        }
    assert tables == {
        ("instruments", "issuers"),
        ("instruments", "issuer_identifiers"),
        ("instruments", "issuer_instrument_links"),
    }
