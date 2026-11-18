"""Stage 9 notes API, ownership, and persistence integration tests."""

from __future__ import annotations

from collections.abc import Generator
from typing import Any
from uuid import uuid4

import pytest
from atlas.api.deps import get_db, get_fixture_provider_for_tests
from atlas.config import clear_settings_cache, get_settings
from atlas.infrastructure.db import reset_engine
from atlas.infrastructure.identity.rate_limit import reset_all_rate_limiters
from atlas.infrastructure.instruments import seed_fixture_instruments
from atlas.infrastructure.persistence.models import Instrument, Note, User
from atlas.infrastructure.research import FixtureResearchProvider
from atlas.main import create_app
from atlas.modules.instruments.domain import INSTRUMENT_TYPE_EQUITY
from atlas.modules.notes.domain import MAX_NOTE_BODY_LENGTH
from atlas.modules.research.domain.models import (
    ResearchContext,
    ResearchSourceMaterial,
    StructuredInstrumentFacts,
)
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

COOKIE = "atlas_session"


@pytest.fixture(autouse=True)
def _reset_auth_limiter() -> Generator[None]:
    reset_all_rate_limiters()
    yield
    reset_all_rate_limiters()


@pytest.fixture
def api_client(db_session: Session) -> Generator[TestClient]:
    clear_settings_cache()
    reset_engine()
    get_fixture_provider_for_tests().set_fail_closed(False)
    seed_fixture_instruments(db_session)

    def override_get_db() -> Generator[Session]:
        yield db_session

    application = create_app()
    application.dependency_overrides[get_db] = override_get_db
    client = TestClient(application, headers={"Origin": get_settings().web_origin})
    try:
        yield client
    finally:
        get_fixture_provider_for_tests().set_fail_closed(False)
        application.dependency_overrides.clear()
        clear_settings_cache()
        reset_engine()


def _register(client: TestClient, email: str | None = None) -> Any:
    return client.post(
        "/api/v1/auth/register",
        json={
            "email": email or f"user-{uuid4().hex[:8]}@example.com",
            "password": "correct-horse-1",
        },
    )


def _auth(client: TestClient, email: str | None = None) -> dict[str, Any]:
    response = _register(client, email=email)
    assert response.status_code == 201
    assert COOKIE in response.cookies
    return response.json()["user"]


def _register_second_user(client: TestClient, *, email: str) -> dict[str, Any]:
    prior = client.cookies.get(COOKIE)
    assert prior is not None
    client.cookies.clear()
    user = _auth(client, email=email)
    assert client.cookies.get(COOKIE) != prior
    return user


def _create_note(client: TestClient, symbol: str = "AAPL", body: str = "thesis") -> dict[str, Any]:
    response = client.post(f"/api/v1/instruments/{symbol}/notes", json={"body": body})
    assert response.status_code == 201
    return response.json()


# --- API happy path ---


def test_list_notes_empty(api_client: TestClient) -> None:
    _auth(api_client)
    response = api_client.get("/api/v1/instruments/AAPL/notes")
    assert response.status_code == 200
    assert response.json() == {"items": []}


def test_create_list_get_update_delete_note(api_client: TestClient, db_session: Session) -> None:
    user = _auth(api_client)
    created = _create_note(api_client, "AAPL", "  Why I watch AAPL  ")
    assert created["symbol"] == "AAPL"
    assert created["body"] == "Why I watch AAPL"
    assert created["created_at"]
    assert created["updated_at"]
    assert "user_id" not in created

    listed = api_client.get("/api/v1/instruments/AAPL/notes")
    assert listed.status_code == 200
    assert len(listed.json()["items"]) == 1
    assert listed.json()["items"][0]["body"] == "Why I watch AAPL"

    note_id = created["id"]
    fetched = api_client.get(f"/api/v1/notes/{note_id}")
    assert fetched.status_code == 200
    assert fetched.json()["body"] == "Why I watch AAPL"

    updated = api_client.patch(
        f"/api/v1/notes/{note_id}",
        json={"body": "Updated thesis"},
    )
    assert updated.status_code == 200
    assert updated.json()["body"] == "Updated thesis"
    assert updated.json()["updated_at"] >= created["updated_at"]

    deleted = api_client.delete(f"/api/v1/notes/{note_id}")
    assert deleted.status_code == 204
    assert api_client.get(f"/api/v1/notes/{note_id}").status_code == 404
    assert api_client.get("/api/v1/instruments/AAPL/notes").json()["items"] == []

    count = db_session.scalar(
        select(func.count()).select_from(Note).where(Note.user_id == user["id"])
    )
    assert count == 0


def test_create_by_instrument_id(api_client: TestClient, db_session: Session) -> None:
    _auth(api_client)
    instrument = db_session.execute(
        select(Instrument).where(Instrument.symbol == "SPY")
    ).scalar_one()
    response = api_client.post(
        f"/api/v1/instruments/{instrument.id}/notes",
        json={"body": "ETF note"},
    )
    assert response.status_code == 201
    assert response.json()["symbol"] == "SPY"


def test_list_filters_by_instrument(api_client: TestClient) -> None:
    _auth(api_client)
    _create_note(api_client, "AAPL", "apple")
    _create_note(api_client, "MSFT", "microsoft")
    aapl = api_client.get("/api/v1/instruments/AAPL/notes")
    msft = api_client.get("/api/v1/instruments/MSFT/notes")
    assert [n["body"] for n in aapl.json()["items"]] == ["apple"]
    assert [n["body"] for n in msft.json()["items"]] == ["microsoft"]


def test_multiple_notes_per_instrument(api_client: TestClient) -> None:
    _auth(api_client)
    _create_note(api_client, "AAPL", "first")
    _create_note(api_client, "AAPL", "second")
    listed = api_client.get("/api/v1/instruments/AAPL/notes")
    bodies = {n["body"] for n in listed.json()["items"]}
    assert bodies == {"first", "second"}


def test_empty_body_rejected(api_client: TestClient) -> None:
    _auth(api_client)
    empty = api_client.post("/api/v1/instruments/AAPL/notes", json={"body": ""})
    assert empty.status_code == 400
    assert empty.json()["error"]["code"] == "VALIDATION"

    whitespace = api_client.post("/api/v1/instruments/AAPL/notes", json={"body": "   "})
    assert whitespace.status_code == 400
    assert whitespace.json()["error"]["code"] == "EMPTY_NOTE_BODY"


def test_note_too_long_rejected(api_client: TestClient) -> None:
    _auth(api_client)
    response = api_client.post(
        "/api/v1/instruments/AAPL/notes",
        json={"body": "x" * (MAX_NOTE_BODY_LENGTH + 1)},
    )
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "VALIDATION"


def test_unsupported_instrument_rejected(api_client: TestClient, db_session: Session) -> None:
    _auth(api_client)
    db_session.add(
        Instrument(
            symbol="OPTX",
            name="Unsupported Option",
            instrument_type="OPTION",
            currency="USD",
            is_active=True,
        )
    )
    db_session.flush()
    response = api_client.post("/api/v1/instruments/OPTX/notes", json={"body": "nope"})
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "UNSUPPORTED_INSTRUMENT"


def test_unknown_instrument_rejected(api_client: TestClient) -> None:
    _auth(api_client)
    response = api_client.post("/api/v1/instruments/NOSUCH/notes", json={"body": "nope"})
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NOT_IN_UNIVERSE"


# --- Ownership / security ---


def test_unauthenticated_rejected(api_client: TestClient) -> None:
    assert api_client.get("/api/v1/instruments/AAPL/notes").status_code == 401
    assert api_client.post("/api/v1/instruments/AAPL/notes", json={"body": "x"}).status_code == 401
    note_id = uuid4()
    assert api_client.get(f"/api/v1/notes/{note_id}").status_code == 401
    assert api_client.patch(f"/api/v1/notes/{note_id}", json={"body": "x"}).status_code == 401
    assert api_client.delete(f"/api/v1/notes/{note_id}").status_code == 401


def test_cross_user_cannot_list_other_notes(api_client: TestClient) -> None:
    _auth(api_client, email="notes-a@example.com")
    _create_note(api_client, "AAPL", "owner secret")

    _register_second_user(api_client, email="notes-b@example.com")
    listed = api_client.get("/api/v1/instruments/AAPL/notes")
    assert listed.status_code == 200
    assert listed.json()["items"] == []


def test_cross_user_get_update_delete_are_not_found(
    api_client: TestClient,
    db_session: Session,
) -> None:
    user_a = _auth(api_client, email="iso-a@example.com")
    created = _create_note(api_client, "MSFT", "private")
    note_id = created["id"]

    _register_second_user(api_client, email="iso-b@example.com")
    assert api_client.get(f"/api/v1/notes/{note_id}").status_code == 404
    assert api_client.get(f"/api/v1/notes/{note_id}").json()["error"]["code"] == "NOTE_NOT_FOUND"

    patched = api_client.patch(f"/api/v1/notes/{note_id}", json={"body": "hijack"})
    assert patched.status_code == 404
    assert patched.json()["error"]["code"] == "NOTE_NOT_FOUND"

    deleted = api_client.delete(f"/api/v1/notes/{note_id}")
    assert deleted.status_code == 404
    assert deleted.json()["error"]["code"] == "NOTE_NOT_FOUND"

    remaining = db_session.scalar(
        select(func.count()).select_from(Note).where(Note.user_id == user_a["id"])
    )
    assert remaining == 1
    row = db_session.execute(select(Note).where(Note.id == note_id)).scalar_one()
    assert row.body == "private"


def test_client_supplied_user_id_ignored(
    api_client: TestClient,
    db_session: Session,
) -> None:
    user = _auth(api_client, email="no-spoof-notes@example.com")
    other = User(email="spoof-notes-target@example.com")
    db_session.add(other)
    db_session.flush()

    response = api_client.post(
        "/api/v1/instruments/AAPL/notes",
        json={"body": "mine", "user_id": str(other.id)},
    )
    # Stage 11: unexpected ownership fields are rejected, not silently ignored.
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "VALIDATION"

    ok = api_client.post(
        "/api/v1/instruments/AAPL/notes",
        json={"body": "mine"},
    )
    assert ok.status_code == 201
    item = db_session.execute(select(Note).where(Note.id == ok.json()["id"])).scalar_one()
    assert str(item.user_id) == user["id"]
    assert item.user_id != other.id


# --- Persistence / FK ---


def test_notes_persist_across_requests(api_client: TestClient) -> None:
    _auth(api_client)
    _create_note(api_client, "AAPL", "persist me")
    first = api_client.get("/api/v1/instruments/AAPL/notes")
    second = api_client.get("/api/v1/instruments/AAPL/notes")
    assert first.json()["items"][0]["body"] == "persist me"
    assert second.json()["items"][0]["body"] == "persist me"


def test_instrument_delete_restricted_while_noted(
    api_client: TestClient,
    db_session: Session,
) -> None:
    _auth(api_client)
    _create_note(api_client, "AAPL", "blocks delete")
    instrument = db_session.execute(
        select(Instrument).where(Instrument.symbol == "AAPL")
    ).scalar_one()
    assert instrument.instrument_type == INSTRUMENT_TYPE_EQUITY

    def noted_count() -> int:
        return db_session.execute(
            select(func.count()).select_from(Note).where(Note.instrument_id == instrument.id)
        ).scalar_one()

    before = noted_count()
    assert before >= 1

    with pytest.raises(IntegrityError), db_session.begin_nested():
        db_session.delete(instrument)
        db_session.flush()

    # Note delete is RESTRICT while notes reference the instrument.
    assert noted_count() == before


def test_deleting_user_cascades_notes(
    api_client: TestClient,
    db_session: Session,
) -> None:
    user_payload = _auth(api_client, email="cascade-notes@example.com")
    _create_note(api_client, "AAPL", "cascade")
    user = db_session.get(User, user_payload["id"])
    assert user is not None
    db_session.delete(user)
    db_session.flush()
    remaining = db_session.scalar(
        select(func.count()).select_from(Note).where(Note.user_id == user_payload["id"])
    )
    assert remaining == 0


# --- Research / AI separation ---


def test_notes_never_passed_to_research_provider(api_client: TestClient) -> None:
    """Private notes must not appear in ResearchContext or provider inputs."""
    _auth(api_client)
    _create_note(api_client, "AAPL", "SECRET_PRIVATE_NOTE_SHOULD_NOT_REACH_LLM")

    # Research generate still works and does not require/consume notes.
    generate = api_client.post(
        "/api/v1/research/AAPL/generate",
        json={"horizon": "SHORT"},
    )
    assert generate.status_code == 202

    facts = StructuredInstrumentFacts(
        symbol="AAPL",
        name="Apple Inc.",
        instrument_type="EQUITY",
        exchange="NASDAQ",
        currency="USD",
    )
    sources = (
        ResearchSourceMaterial(
            source="fixture",
            source_type="fixture",
            excerpt="Public fixture excerpt only.",
        ),
    )
    context = ResearchContext(
        instrument_id=uuid4(),
        horizon="SHORT",
        facts=facts,
        sources=sources,
    )
    dumped = repr(context) + repr(facts) + "".join(s.excerpt for s in sources)
    assert "SECRET_PRIVATE_NOTE_SHOULD_NOT_REACH_LLM" not in dumped

    provider = FixtureResearchProvider()
    result = provider.generate(context)
    assert "SECRET_PRIVATE_NOTE_SHOULD_NOT_REACH_LLM" not in result.body
    assert all(
        "SECRET_PRIVATE_NOTE_SHOULD_NOT_REACH_LLM" not in e.claim_excerpt for e in result.evidence
    )


def test_research_context_has_no_notes_field() -> None:
    """Guardrail: ResearchContext / pipeline must not carry private notes."""
    assert "notes" not in ResearchContext.__dataclass_fields__
    assert "note" not in ResearchContext.__dataclass_fields__
    assert "private_notes" not in ResearchContext.__dataclass_fields__

    import inspect

    from atlas.application.research_pipeline import ResearchPipeline

    source = inspect.getsource(ResearchPipeline._run_pipeline)
    assert "NotesService" not in source
    assert "NotesRepository" not in source
    assert "private_notes" not in source
    assert "ResearchContext(" in source
