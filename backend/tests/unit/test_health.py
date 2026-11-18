"""Health and readiness endpoint tests."""

from unittest.mock import patch

from atlas.main import create_app
from fastapi.testclient import TestClient


def test_health_returns_ok() -> None:
    client = TestClient(create_app())
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert "X-Request-ID" in response.headers


def test_health_propagates_request_id() -> None:
    client = TestClient(create_app())
    response = client.get("/health", headers={"X-Request-ID": "test-req-1"})
    assert response.headers["X-Request-ID"] == "test-req-1"


def test_ready_ok_when_database_up() -> None:
    client = TestClient(create_app())
    with patch(
        "atlas.api.health.check_database_connectivity",
        return_value=True,
    ):
        response = client.get("/ready")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["database"] == "up"
    assert "database_url" not in body
    assert "password" not in str(body).lower()


def test_ready_unavailable_when_database_down() -> None:
    client = TestClient(create_app())
    with patch(
        "atlas.api.health.check_database_connectivity",
        return_value=False,
    ):
        response = client.get("/ready")
    assert response.status_code == 503
    body = response.json()
    assert body["status"] == "unavailable"
    assert body["database"] == "down"
    assert "database_url" not in body
