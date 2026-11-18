"""Stage 2 Research Foundation schema (Tech Spec §6).

Revision ID: 0002_stage2_research_foundation
Revises: 0001_stage1_baseline
Create Date: 2026-08-27

Creates the v0.1 PostgreSQL schemas and tables. Intentionally absent
(POD-5, POD-7, POD-9; Tech Spec §6.4): predictions, decisions,
market_context, orders, fills, broker_accounts, alerts, cash_ledger, tax_lots.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0002_stage2_research_foundation"
down_revision: str | None = "0001_stage1_baseline"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SCHEMAS = (
    "identity",
    "instruments",
    "market_data",
    "portfolio",
    "watchlist",
    "research",
    "evidence",
    "notes",
    "jobs",
)


def upgrade() -> None:
    """Create Research Foundation schemas and tables."""
    op.execute("CREATE EXTENSION IF NOT EXISTS citext")
    for schema in SCHEMAS:
        op.execute(sa.text(f"CREATE SCHEMA IF NOT EXISTS {schema}"))

    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("email", postgresql.CITEXT(), nullable=False),
        sa.Column("auth_subject", sa.Text(), nullable=True),
        sa.Column("password_hash", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_users"),
        sa.UniqueConstraint("email", name="uq_users_email"),
        schema="identity",
    )

    op.create_table(
        "sessions",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("token_hash", sa.Text(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["identity.users.id"],
            name="fk_sessions_user_id_users",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_sessions"),
        sa.UniqueConstraint("token_hash", name="uq_sessions_token_hash"),
        schema="identity",
    )
    op.create_index("ix_sessions_user_id", "sessions", ["user_id"], schema="identity")

    op.create_table(
        "instruments",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("symbol", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("instrument_type", sa.Text(), nullable=False),
        sa.Column("exchange", sa.Text(), nullable=True),
        sa.Column("currency", sa.CHAR(length=3), server_default=sa.text("'USD'"), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("profile_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("currency = 'USD'", name="ck_instruments_currency_usd"),
        sa.CheckConstraint("symbol = upper(symbol)", name="ck_instruments_symbol_uppercase"),
        sa.PrimaryKeyConstraint("id", name="pk_instruments"),
        sa.UniqueConstraint("symbol", name="uq_instruments_symbol"),
        schema="instruments",
    )

    op.create_table(
        "portfolios",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("base_currency", sa.CHAR(length=3), server_default=sa.text("'USD'"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("base_currency = 'USD'", name="ck_portfolios_base_currency_usd"),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["identity.users.id"],
            name="fk_portfolios_user_id_users",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_portfolios"),
        sa.UniqueConstraint("user_id", name="uq_portfolios_user_id"),
        schema="portfolio",
    )

    op.create_table(
        "holdings",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("portfolio_id", sa.Uuid(), nullable=False),
        sa.Column("instrument_id", sa.Uuid(), nullable=False),
        sa.Column("quantity", sa.Numeric(20, 8), nullable=False),
        sa.Column("average_cost", sa.Numeric(20, 8), nullable=True),
        sa.Column("acquired_on", sa.Date(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("quantity > 0", name="ck_holdings_quantity_positive"),
        sa.ForeignKeyConstraint(
            ["instrument_id"],
            ["instruments.instruments.id"],
            name="fk_holdings_instrument_id_instruments",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["portfolio_id"],
            ["portfolio.portfolios.id"],
            name="fk_holdings_portfolio_id_portfolios",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_holdings"),
        sa.UniqueConstraint(
            "portfolio_id",
            "instrument_id",
            name="uq_holdings_portfolio_id_instrument_id",
        ),
        schema="portfolio",
    )
    op.create_index("ix_holdings_portfolio_id", "holdings", ["portfolio_id"], schema="portfolio")
    op.create_index("ix_holdings_instrument_id", "holdings", ["instrument_id"], schema="portfolio")

    op.create_table(
        "watchlist_items",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("instrument_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["instrument_id"],
            ["instruments.instruments.id"],
            name="fk_watchlist_items_instrument_id_instruments",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["identity.users.id"],
            name="fk_watchlist_items_user_id_users",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_watchlist_items"),
        sa.UniqueConstraint(
            "user_id",
            "instrument_id",
            name="uq_watchlist_items_user_id_instrument_id",
        ),
        schema="watchlist",
    )
    op.create_index("ix_watchlist_items_user_id", "watchlist_items", ["user_id"], schema="watchlist")
    op.create_index(
        "ix_watchlist_items_instrument_id",
        "watchlist_items",
        ["instrument_id"],
        schema="watchlist",
    )

    op.create_table(
        "market_quotes",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("instrument_id", sa.Uuid(), nullable=False),
        sa.Column("price", sa.Numeric(20, 8), nullable=False),
        sa.Column("currency", sa.CHAR(length=3), nullable=False),
        sa.Column("as_of", sa.DateTime(timezone=True), nullable=False),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("is_delayed", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("currency = 'USD'", name="ck_market_quotes_currency_usd"),
        sa.ForeignKeyConstraint(
            ["instrument_id"],
            ["instruments.instruments.id"],
            name="fk_market_quotes_instrument_id_instruments",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_market_quotes"),
        schema="market_data",
    )
    op.execute(
        "CREATE INDEX ix_market_quotes_instrument_id_as_of "
        "ON market_data.market_quotes (instrument_id, as_of DESC)"
    )

    op.create_table(
        "market_price_history",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("instrument_id", sa.Uuid(), nullable=False),
        sa.Column("session_date", sa.Date(), nullable=False),
        sa.Column("open", sa.Numeric(20, 8), nullable=True),
        sa.Column("high", sa.Numeric(20, 8), nullable=True),
        sa.Column("low", sa.Numeric(20, 8), nullable=True),
        sa.Column("close", sa.Numeric(20, 8), nullable=False),
        sa.Column("volume", sa.Numeric(20, 8), nullable=True),
        sa.Column("adjustment_policy", sa.Text(), nullable=False),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["instrument_id"],
            ["instruments.instruments.id"],
            name="fk_market_price_history_instrument_id_instruments",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_market_price_history"),
        sa.UniqueConstraint(
            "instrument_id",
            "session_date",
            "adjustment_policy",
            "source",
            name="uq_market_price_history_instrument_session_policy_source",
        ),
        schema="market_data",
    )
    op.create_index(
        "ix_market_price_history_instrument_id_session_date",
        "market_price_history",
        ["instrument_id", "session_date"],
        schema="market_data",
    )

    op.create_table(
        "research_artifacts",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("instrument_id", sa.Uuid(), nullable=False),
        sa.Column("horizon", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("body", sa.Text(), nullable=True),
        sa.Column("model_version", sa.Text(), nullable=True),
        sa.Column("prompt_version", sa.Text(), nullable=True),
        sa.Column("input_digest", sa.Text(), nullable=True),
        sa.Column("validation_errors", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("generated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=True),
        sa.CheckConstraint(
            "horizon IN ('SHORT', 'MEDIUM', 'LONG')",
            name="ck_research_artifacts_horizon_vocabulary",
        ),
        sa.CheckConstraint(
            "status IN ('PENDING', 'READY', 'REJECTED', 'FAILED')",
            name="ck_research_artifacts_status_values",
        ),
        sa.ForeignKeyConstraint(
            ["instrument_id"],
            ["instruments.instruments.id"],
            name="fk_research_artifacts_instrument_id_instruments",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["identity.users.id"],
            name="fk_research_artifacts_user_id_users",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_research_artifacts"),
        schema="research",
    )
    op.create_index(
        "ix_research_artifacts_instrument_id",
        "research_artifacts",
        ["instrument_id"],
        schema="research",
    )
    op.create_index("ix_research_artifacts_user_id", "research_artifacts", ["user_id"], schema="research")

    op.create_table(
        "evidence",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("source_type", sa.Text(), nullable=False),
        sa.Column("source_url", sa.Text(), nullable=True),
        sa.Column("source_published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("captured_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("instrument_id", sa.Uuid(), nullable=True),
        sa.Column("horizon", sa.Text(), nullable=True),
        sa.Column("claim_excerpt", sa.Text(), nullable=False),
        sa.Column("generated_artifact_id", sa.Uuid(), nullable=True),
        sa.Column("model_version", sa.Text(), nullable=True),
        sa.Column("prompt_version", sa.Text(), nullable=True),
        sa.Column("integrity_hash", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(
            "horizon IS NULL OR horizon IN ('SHORT', 'MEDIUM', 'LONG')",
            name="ck_evidence_horizon_vocabulary",
        ),
        sa.ForeignKeyConstraint(
            ["generated_artifact_id"],
            ["research.research_artifacts.id"],
            name="fk_evidence_generated_artifact_id_research_artifacts",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["instrument_id"],
            ["instruments.instruments.id"],
            name="fk_evidence_instrument_id_instruments",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_evidence"),
        schema="evidence",
    )
    op.create_index("ix_evidence_instrument_id", "evidence", ["instrument_id"], schema="evidence")
    op.create_index(
        "ix_evidence_generated_artifact_id",
        "evidence",
        ["generated_artifact_id"],
        schema="evidence",
    )

    op.create_table(
        "research_artifact_evidence",
        sa.Column("research_artifact_id", sa.Uuid(), nullable=False),
        sa.Column("evidence_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["evidence_id"],
            ["evidence.evidence.id"],
            name="fk_artifact_evidence_evidence_id",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["research_artifact_id"],
            ["research.research_artifacts.id"],
            name="fk_artifact_evidence_artifact_id",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint(
            "research_artifact_id",
            "evidence_id",
            name="pk_research_artifact_evidence",
        ),
        schema="research",
    )

    op.create_table(
        "notes",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("instrument_id", sa.Uuid(), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["instrument_id"],
            ["instruments.instruments.id"],
            name="fk_notes_instrument_id_instruments",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["identity.users.id"],
            name="fk_notes_user_id_users",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_notes"),
        schema="notes",
    )
    op.create_index("ix_notes_user_id", "notes", ["user_id"], schema="notes")
    op.create_index("ix_notes_instrument_id", "notes", ["instrument_id"], schema="notes")

    op.create_table(
        "jobs",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("job_class", sa.Text(), nullable=False),
        sa.Column(
            "payload",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("status", sa.Text(), server_default=sa.text("'PENDING'"), nullable=False),
        sa.Column("idempotency_key", sa.Text(), nullable=True),
        sa.Column("attempts", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("available_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("locked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(
            "status IN ('PENDING', 'RUNNING', 'SUCCEEDED', 'FAILED', 'DEAD')",
            name="ck_jobs_status_values",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_jobs"),
        sa.UniqueConstraint("idempotency_key", name="uq_jobs_idempotency_key"),
        schema="jobs",
    )
    op.create_index("ix_jobs_status_available_at", "jobs", ["status", "available_at"], schema="jobs")


def downgrade() -> None:
    """Drop Research Foundation tables and schemas."""
    op.drop_index("ix_jobs_status_available_at", table_name="jobs", schema="jobs")
    op.drop_table("jobs", schema="jobs")

    op.drop_index("ix_notes_instrument_id", table_name="notes", schema="notes")
    op.drop_index("ix_notes_user_id", table_name="notes", schema="notes")
    op.drop_table("notes", schema="notes")

    op.drop_table("research_artifact_evidence", schema="research")

    op.drop_index("ix_evidence_generated_artifact_id", table_name="evidence", schema="evidence")
    op.drop_index("ix_evidence_instrument_id", table_name="evidence", schema="evidence")
    op.drop_table("evidence", schema="evidence")

    op.drop_index("ix_research_artifacts_user_id", table_name="research_artifacts", schema="research")
    op.drop_index(
        "ix_research_artifacts_instrument_id",
        table_name="research_artifacts",
        schema="research",
    )
    op.drop_table("research_artifacts", schema="research")

    op.drop_index(
        "ix_market_price_history_instrument_id_session_date",
        table_name="market_price_history",
        schema="market_data",
    )
    op.drop_table("market_price_history", schema="market_data")

    op.execute("DROP INDEX IF EXISTS market_data.ix_market_quotes_instrument_id_as_of")
    op.drop_table("market_quotes", schema="market_data")

    op.drop_index("ix_watchlist_items_instrument_id", table_name="watchlist_items", schema="watchlist")
    op.drop_index("ix_watchlist_items_user_id", table_name="watchlist_items", schema="watchlist")
    op.drop_table("watchlist_items", schema="watchlist")

    op.drop_index("ix_holdings_instrument_id", table_name="holdings", schema="portfolio")
    op.drop_index("ix_holdings_portfolio_id", table_name="holdings", schema="portfolio")
    op.drop_table("holdings", schema="portfolio")
    op.drop_table("portfolios", schema="portfolio")

    op.drop_table("instruments", schema="instruments")

    op.drop_index("ix_sessions_user_id", table_name="sessions", schema="identity")
    op.drop_table("sessions", schema="identity")
    op.drop_table("users", schema="identity")

    for schema in reversed(SCHEMAS):
        op.execute(sa.text(f"DROP SCHEMA IF EXISTS {schema}"))

    op.execute("DROP EXTENSION IF EXISTS citext")
