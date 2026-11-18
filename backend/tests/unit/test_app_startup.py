"""Application startup and factory tests."""

from atlas.main import app, create_app
from fastapi import FastAPI
from fastapi.testclient import TestClient


def test_create_app_returns_fastapi() -> None:
    application = create_app()
    assert isinstance(application, FastAPI)
    assert application.title == "Atlas"


def test_module_app_is_fastapi() -> None:
    assert isinstance(app, FastAPI)
    assert app.title == "Atlas"


def test_health_routes_registered() -> None:
    client = TestClient(app)
    assert client.get("/health").status_code == 200
    assert client.get("/ready").status_code in {200, 503}


def test_auth_routes_registered() -> None:
    client = TestClient(app)
    # Unauthenticated /me must use the auth envelope (not a missing route).
    response = client.get("/api/v1/auth/me")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "UNAUTHENTICATED"


def test_app_starts_with_test_client() -> None:
    client = TestClient(create_app())
    response = client.get("/health")
    assert response.status_code == 200
