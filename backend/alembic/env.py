"""Alembic migration environment.

Uses application Settings.DATABASE_URL. Stage 2 binds Base.metadata
(including PostgreSQL schemas) so autogenerate can compare against the
Research Foundation schema.
"""

from __future__ import annotations

from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool

from atlas.config import get_settings
from atlas.infrastructure.persistence import Base

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata

ATLAS_SCHEMAS = {
    "identity",
    "instruments",
    "market_data",
    "portfolio",
    "watchlist",
    "research",
    "evidence",
    "notes",
    "jobs",
}


def get_url() -> str:
    """Resolve database URL from validated application settings."""
    return get_settings().database_url


def include_name(name: str | None, type_: str, parent_names: dict[str, str | None]) -> bool:
    """Limit autogenerate comparison to Atlas schemas."""
    del parent_names
    if type_ == "schema":
        return name in ATLAS_SCHEMAS
    return True


def _configure_context(**kwargs: object) -> None:
    context.configure(
        target_metadata=target_metadata,
        compare_type=True,
        include_schemas=True,
        include_name=include_name,
        **kwargs,
    )


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode."""
    _configure_context(
        url=get_url(),
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode."""
    configuration = config.get_section(config.config_ini_section) or {}
    configuration["sqlalchemy.url"] = get_url()
    connectable = engine_from_config(
        configuration,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        _configure_context(connection=connection)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
