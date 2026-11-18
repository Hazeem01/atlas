"""Bootstrap smoke: package import boundaries exist."""

from atlas import __version__
from atlas.main import app, create_app


def test_package_version() -> None:
    assert __version__ == "0.1.0"


def test_create_app_returns_fastapi() -> None:
    application = create_app()
    assert application.title == "Atlas"
    assert app.title == "Atlas"


def test_calculation_kernel_package_exists() -> None:
    """Calculation remains an isolated package (no API/LLM coupling in Stage 1)."""
    import atlas.calculation as calculation

    assert calculation.__name__ == "atlas.calculation"


def test_persistence_models_load() -> None:
    from atlas.infrastructure.persistence import Base, Evidence, Instrument, User

    table_keys = {(t.schema, t.name) for t in Base.metadata.tables.values()}
    assert ("identity", "users") in table_keys
    assert ("evidence", "evidence") in table_keys
    assert User.__tablename__ == "users"
    assert Instrument.__tablename__ == "instruments"
    assert Evidence.__tablename__ == "evidence"
