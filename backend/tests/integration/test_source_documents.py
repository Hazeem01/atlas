"""Source document identity boundary — schema, repository, and integrity tests.

No SEC/EDGAR network calls. No public source-document API. Additive schema only.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from atlas.infrastructure.evidence import SqlAlchemyEvidenceRepository
from atlas.infrastructure.issuers import SqlAlchemyIssuerRepository
from atlas.infrastructure.persistence.models import Evidence, Issuer, SourceDocument
from atlas.infrastructure.source_documents import SqlAlchemySourceDocumentRepository
from atlas.modules.evidence.domain.errors import EvidenceTemporalError
from atlas.modules.evidence.domain.temporal import REASON_PUBLISHED_AFTER_CAPTURE
from atlas.modules.instruments.domain.instrument_type import INSTRUMENT_TYPE_EQUITY
from atlas.modules.issuers.domain.errors import IssuerNotFoundError
from atlas.modules.source_documents.domain.errors import (
    DuplicateSourceDocumentError,
    InvalidSourceDocumentError,
    SourceDocumentNotFoundError,
)
from atlas.modules.source_documents.domain.source_systems import (
    SOURCE_SYSTEM_SEC_EDGAR,
    InvalidSourceSystemError,
)
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from tests.integration.factories import create_instrument


def _assert_constraint(exc: IntegrityError, name: str) -> None:
    detail = str(exc.orig) if exc.orig is not None else str(exc)
    assert name in detail, detail


def _captured() -> datetime:
    return datetime(2026, 6, 1, 15, 0, tzinfo=UTC)


def _published() -> datetime:
    return datetime(2026, 5, 31, 15, 0, tzinfo=UTC)


def _create_issuer(db_session: Session, name: str = "Doc Issuer"):
    return SqlAlchemyIssuerRepository(db_session).create_issuer(name=name)


def test_create_document_assigns_atlas_uuid(db_session: Session) -> None:
    issuer = _create_issuer(db_session)
    repo = SqlAlchemySourceDocumentRepository(db_session)
    doc = repo.create(
        issuer_id=issuer.id,
        source_system=SOURCE_SYSTEM_SEC_EDGAR,
        external_document_id="0000320193-24-000123",
        document_type="10-K",
        source_url="https://example.test/a",
        source_published_at=_published(),
        captured_at=_captured(),
    )
    assert doc.id is not None
    assert doc.issuer_id == issuer.id
    assert doc.source_system == SOURCE_SYSTEM_SEC_EDGAR
    loaded = repo.get_by_id(doc.id)
    assert loaded is not None
    assert loaded.id == doc.id
    assert loaded.external_document_id == "0000320193-24-000123"


def test_document_primary_key_is_uuid_not_url_or_accession(db_engine) -> None:
    with db_engine.connect() as conn:
        columns = {
            row[0]: row[1]
            for row in conn.execute(
                text(
                    """
                    SELECT column_name, data_type
                    FROM information_schema.columns
                    WHERE table_schema = 'research' AND table_name = 'source_documents'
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
                    WHERE n.nspname = 'research'
                      AND c.relname = 'source_documents'
                      AND i.indisprimary
                    """
                )
            ).scalars()
        )
    assert pk_cols == ["id"]
    assert columns["id"] == "uuid"
    assert "accession" not in columns
    assert "ticker" not in columns
    assert "symbol" not in columns
    assert "instrument_id" not in columns
    assert "filename" not in columns
    assert "raw_object_key" not in columns
    assert "raw_digest" not in columns


def test_issuer_association_and_multiple_documents(db_session: Session) -> None:
    issuer = _create_issuer(db_session)
    repo = SqlAlchemySourceDocumentRepository(db_session)
    first = repo.create(
        issuer_id=issuer.id,
        source_system=SOURCE_SYSTEM_SEC_EDGAR,
        external_document_id="0000320193-24-000001",
        document_type="10-K",
        captured_at=_captured(),
        source_published_at=_published(),
    )
    second = repo.create(
        issuer_id=issuer.id,
        source_system=SOURCE_SYSTEM_SEC_EDGAR,
        external_document_id="0000320193-24-000002",
        document_type="10-Q",
        captured_at=_captured(),
        source_published_at=_published(),
    )
    listed = repo.list_for_issuer(issuer.id)
    assert {row.id for row in listed} == {first.id, second.id}
    assert all(row.issuer_id == issuer.id for row in listed)


def test_external_identifier_uniqueness_rejects_duplicate(db_session: Session) -> None:
    issuer = _create_issuer(db_session)
    repo = SqlAlchemySourceDocumentRepository(db_session)
    repo.create(
        issuer_id=issuer.id,
        source_system=SOURCE_SYSTEM_SEC_EDGAR,
        external_document_id="0000320193-24-000999",
        document_type="10-K",
        captured_at=_captured(),
    )
    other = _create_issuer(db_session, name="Other Issuer")
    with pytest.raises(DuplicateSourceDocumentError):
        repo.create(
            issuer_id=other.id,
            source_system=SOURCE_SYSTEM_SEC_EDGAR,
            external_document_id="0000320193-24-000999",
            document_type="10-K/A",
            captured_at=_captured(),
        )


def test_same_url_different_document_identities_allowed(db_session: Session) -> None:
    issuer = _create_issuer(db_session)
    repo = SqlAlchemySourceDocumentRepository(db_session)
    shared_url = "https://example.test/shared-locator"
    a = repo.create(
        issuer_id=issuer.id,
        source_system=SOURCE_SYSTEM_SEC_EDGAR,
        external_document_id="acc-aaa",
        document_type="8-K",
        source_url=shared_url,
        captured_at=_captured(),
    )
    b = repo.create(
        issuer_id=issuer.id,
        source_system=SOURCE_SYSTEM_SEC_EDGAR,
        external_document_id="acc-bbb",
        document_type="8-K",
        source_url=shared_url,
        captured_at=_captured(),
    )
    assert a.id != b.id
    assert a.source_url == b.source_url == shared_url


def test_nullable_url_allowed(db_session: Session) -> None:
    issuer = _create_issuer(db_session)
    repo = SqlAlchemySourceDocumentRepository(db_session)
    doc = repo.create(
        issuer_id=issuer.id,
        source_system=SOURCE_SYSTEM_SEC_EDGAR,
        external_document_id="acc-no-url",
        document_type="10-K",
        source_url=None,
        captured_at=_captured(),
    )
    assert doc.source_url is None


def test_blank_url_rejected_by_repository(db_session: Session) -> None:
    issuer = _create_issuer(db_session)
    repo = SqlAlchemySourceDocumentRepository(db_session)
    with pytest.raises(InvalidSourceDocumentError):
        repo.create(
            issuer_id=issuer.id,
            source_system=SOURCE_SYSTEM_SEC_EDGAR,
            external_document_id="acc-blank-url",
            document_type="10-K",
            source_url="   ",
            captured_at=_captured(),
        )


def test_valid_publication_and_capture_timestamps(db_session: Session) -> None:
    issuer = _create_issuer(db_session)
    repo = SqlAlchemySourceDocumentRepository(db_session)
    doc = repo.create(
        issuer_id=issuer.id,
        source_system=SOURCE_SYSTEM_SEC_EDGAR,
        external_document_id="acc-temporal-ok",
        document_type="10-K",
        source_published_at=_published(),
        captured_at=_captured(),
    )
    assert doc.source_published_at == _published()
    assert doc.captured_at == _captured()


def test_equal_publication_and_capture_allowed(db_session: Session) -> None:
    issuer = _create_issuer(db_session)
    repo = SqlAlchemySourceDocumentRepository(db_session)
    instant = _captured()
    doc = repo.create(
        issuer_id=issuer.id,
        source_system=SOURCE_SYSTEM_SEC_EDGAR,
        external_document_id="acc-temporal-eq",
        document_type="10-K",
        source_published_at=instant,
        captured_at=instant,
    )
    assert doc.source_published_at == instant


def test_publication_after_capture_rejected(db_session: Session) -> None:
    issuer = _create_issuer(db_session)
    repo = SqlAlchemySourceDocumentRepository(db_session)
    with pytest.raises(EvidenceTemporalError) as exc_info:
        repo.create(
            issuer_id=issuer.id,
            source_system=SOURCE_SYSTEM_SEC_EDGAR,
            external_document_id="acc-temporal-bad",
            document_type="10-K",
            source_published_at=_captured() + timedelta(seconds=1),
            captured_at=_captured(),
        )
    assert exc_info.value.reason == REASON_PUBLISHED_AFTER_CAPTURE
    assert db_session.execute(select(SourceDocument)).scalars().all() == []


def test_missing_publication_timestamp_allowed(db_session: Session) -> None:
    issuer = _create_issuer(db_session)
    repo = SqlAlchemySourceDocumentRepository(db_session)
    doc = repo.create(
        issuer_id=issuer.id,
        source_system=SOURCE_SYSTEM_SEC_EDGAR,
        external_document_id="acc-no-pub",
        document_type="10-K",
        source_published_at=None,
        captured_at=_captured(),
    )
    assert doc.source_published_at is None


def test_db_rejects_publication_after_capture(db_session: Session) -> None:
    issuer = _create_issuer(db_session)
    row = SourceDocument(
        issuer_id=issuer.id,
        source_system=SOURCE_SYSTEM_SEC_EDGAR,
        external_document_id="acc-db-temporal",
        document_type="10-K",
        source_published_at=_captured() + timedelta(hours=1),
        captured_at=_captured(),
    )
    with pytest.raises(IntegrityError) as exc_info, db_session.begin_nested():
        db_session.add(row)
        db_session.flush()
    _assert_constraint(exc_info.value, "ck_source_documents_source_published_at_not_after_capture")


def test_unknown_source_system_rejected(db_session: Session) -> None:
    issuer = _create_issuer(db_session)
    repo = SqlAlchemySourceDocumentRepository(db_session)
    with pytest.raises(InvalidSourceSystemError):
        repo.create(
            issuer_id=issuer.id,
            source_system="NEWS_WIRE",
            external_document_id="acc-bad-system",
            document_type="article",
            captured_at=_captured(),
        )


def test_unknown_issuer_rejected(db_session: Session) -> None:
    repo = SqlAlchemySourceDocumentRepository(db_session)
    with pytest.raises(IssuerNotFoundError):
        repo.create(
            issuer_id=uuid4(),
            source_system=SOURCE_SYSTEM_SEC_EDGAR,
            external_document_id="acc-missing-issuer",
            document_type="10-K",
            captured_at=_captured(),
        )


def test_amendment_metadata_optional(db_session: Session) -> None:
    issuer = _create_issuer(db_session)
    repo = SqlAlchemySourceDocumentRepository(db_session)
    doc = repo.create(
        issuer_id=issuer.id,
        source_system=SOURCE_SYSTEM_SEC_EDGAR,
        external_document_id="acc-amendment",
        document_type="10-K/A",
        captured_at=_captured(),
        amendment_of_external_id="acc-original",
    )
    assert doc.amendment_of_external_id == "acc-original"


def test_get_by_external_id(db_session: Session) -> None:
    issuer = _create_issuer(db_session)
    repo = SqlAlchemySourceDocumentRepository(db_session)
    created = repo.create(
        issuer_id=issuer.id,
        source_system=SOURCE_SYSTEM_SEC_EDGAR,
        external_document_id="acc-lookup",
        document_type="10-Q",
        captured_at=_captured(),
    )
    found = repo.get_by_external_id(
        source_system=SOURCE_SYSTEM_SEC_EDGAR,
        external_document_id="acc-lookup",
    )
    assert found is not None
    assert found.id == created.id


def test_evidence_may_reference_source_document(db_session: Session) -> None:
    issuer = _create_issuer(db_session)
    instrument = create_instrument(
        db_session,
        symbol="SDC1",
        instrument_type=INSTRUMENT_TYPE_EQUITY,
    )
    docs = SqlAlchemySourceDocumentRepository(db_session)
    doc = docs.create(
        issuer_id=issuer.id,
        source_system=SOURCE_SYSTEM_SEC_EDGAR,
        external_document_id="acc-evidence-link",
        document_type="10-K",
        source_url="https://example.test/ev",
        source_published_at=_published(),
        captured_at=_captured(),
    )
    evidence_repo = SqlAlchemyEvidenceRepository(db_session)
    record = evidence_repo.create(
        source="sec-edgar",
        source_type="SEC_FILING",
        claim_excerpt="Revenue increased year over year.",
        captured_at=_captured(),
        source_url="https://example.test/ev",
        source_published_at=_published(),
        instrument_id=instrument.id,
        source_document_id=doc.id,
    )
    assert record.source_document_id == doc.id
    loaded = evidence_repo.get_by_id(record.id)
    assert loaded is not None
    assert loaded.source_document_id == doc.id


def test_evidence_source_document_relationship_nullable(db_session: Session) -> None:
    instrument = create_instrument(
        db_session,
        symbol="SDC2",
        instrument_type=INSTRUMENT_TYPE_EQUITY,
    )
    evidence_repo = SqlAlchemyEvidenceRepository(db_session)
    record = evidence_repo.create(
        source="fixture",
        source_type="STRUCTURED_FIELD",
        claim_excerpt="Existing Evidence without a document still works.",
        captured_at=_captured(),
        source_published_at=_published(),
        instrument_id=instrument.id,
    )
    assert record.source_document_id is None


def test_evidence_fk_rejects_unknown_document(db_session: Session) -> None:
    instrument = create_instrument(
        db_session,
        symbol="SDC3",
        instrument_type=INSTRUMENT_TYPE_EQUITY,
    )
    evidence_repo = SqlAlchemyEvidenceRepository(db_session)
    with pytest.raises(IntegrityError) as exc_info, db_session.begin_nested():
        evidence_repo.create(
            source="sec-edgar",
            source_type="SEC_FILING",
            claim_excerpt="Must not attach a missing document.",
            captured_at=_captured(),
            instrument_id=instrument.id,
            source_document_id=uuid4(),
        )
    _assert_constraint(exc_info.value, "fk_evidence_source_document_id_source_documents")
    assert db_session.execute(select(Evidence)).scalars().all() == []


def test_delete_document_restricted_when_evidence_references(db_session: Session) -> None:
    issuer = _create_issuer(db_session)
    instrument = create_instrument(
        db_session,
        symbol="SDC4",
        instrument_type=INSTRUMENT_TYPE_EQUITY,
    )
    docs = SqlAlchemySourceDocumentRepository(db_session)
    doc = docs.create(
        issuer_id=issuer.id,
        source_system=SOURCE_SYSTEM_SEC_EDGAR,
        external_document_id="acc-delete-restrict",
        document_type="10-K",
        captured_at=_captured(),
    )
    SqlAlchemyEvidenceRepository(db_session).create(
        source="sec-edgar",
        source_type="SEC_FILING",
        claim_excerpt="Linked claim blocks document deletion.",
        captured_at=_captured(),
        instrument_id=instrument.id,
        source_document_id=doc.id,
    )
    with pytest.raises(IntegrityError) as exc_info, db_session.begin_nested():
        docs.delete(doc.id)
    _assert_constraint(exc_info.value, "fk_evidence_source_document_id_source_documents")
    assert docs.get_by_id(doc.id) is not None


def test_delete_document_without_evidence_succeeds(db_session: Session) -> None:
    issuer = _create_issuer(db_session)
    docs = SqlAlchemySourceDocumentRepository(db_session)
    doc = docs.create(
        issuer_id=issuer.id,
        source_system=SOURCE_SYSTEM_SEC_EDGAR,
        external_document_id="acc-delete-ok",
        document_type="10-K",
        captured_at=_captured(),
    )
    docs.delete(doc.id)
    assert docs.get_by_id(doc.id) is None


def test_delete_missing_document_raises(db_session: Session) -> None:
    docs = SqlAlchemySourceDocumentRepository(db_session)
    with pytest.raises(SourceDocumentNotFoundError):
        docs.delete(uuid4())


def test_issuer_delete_restricted_when_documents_exist(db_session: Session) -> None:
    issuer = _create_issuer(db_session)
    SqlAlchemySourceDocumentRepository(db_session).create(
        issuer_id=issuer.id,
        source_system=SOURCE_SYSTEM_SEC_EDGAR,
        external_document_id="acc-issuer-restrict",
        document_type="10-K",
        captured_at=_captured(),
    )
    row = db_session.get(Issuer, issuer.id)
    assert row is not None
    with pytest.raises(IntegrityError) as exc_info, db_session.begin_nested():
        db_session.delete(row)
        db_session.flush()
    _assert_constraint(exc_info.value, "fk_source_documents_issuer_id_issuers")


def test_source_document_constraints_registered(db_engine) -> None:
    expected = {
        "ck_source_documents_source_system_vocabulary",
        "ck_source_documents_external_document_id_not_blank",
        "ck_source_documents_document_type_not_blank",
        "ck_source_documents_source_url_not_blank",
        "ck_source_documents_amendment_of_external_id_not_blank",
        "ck_source_documents_source_published_at_not_after_capture",
    }
    with db_engine.connect() as conn:
        names = set(
            conn.execute(
                text(
                    """
                    SELECT con.conname
                    FROM pg_constraint con
                    JOIN pg_class rel ON rel.oid = con.conrelid
                    JOIN pg_namespace nsp ON nsp.oid = rel.relnamespace
                    WHERE nsp.nspname = 'research'
                      AND rel.relname = 'source_documents'
                      AND con.contype = 'c'
                    """
                )
            ).scalars()
        )
    assert expected <= names


def test_evidence_source_document_column_exists_and_nullable(db_engine) -> None:
    with db_engine.connect() as conn:
        row = conn.execute(
            text(
                """
                SELECT data_type, is_nullable
                FROM information_schema.columns
                WHERE table_schema = 'evidence'
                  AND table_name = 'evidence'
                  AND column_name = 'source_document_id'
                """
            )
        ).one()
    assert row[0] == "uuid"
    assert row[1] == "YES"
