"""Issuer identity tables (Atlas UUID + external identifiers + instrument links).

Revision ID: 0004_issuer_identity
Revises: 0003_evidence_database_checks
Create Date: 2026-09-11

Additive only. Does not rewrite instruments, holdings, watchlists, Evidence,
or symbol semantics. Does not authorise SEC/EDGAR network access,
source_documents, or fundamental_facts.

Constraint ``name`` arguments for CHECKs are short tokens; Alembic applies the
project naming convention ``ck_%(table_name)s_%(constraint_name)s`` (same pattern
as migration ``0003``).
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0004_issuer_identity"
down_revision: str | None = "0003_evidence_database_checks"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_BLANK = r"E' \t\n\r'"


def upgrade() -> None:
    """Create issuer identity tables in the instruments schema."""
    op.create_table(
        "issuers",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            f"char_length(btrim(name, {_BLANK})) > 0",
            name="name_not_blank",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_issuers"),
        schema="instruments",
    )

    op.create_table(
        "issuer_identifiers",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("issuer_id", sa.Uuid(), nullable=False),
        sa.Column("id_system", sa.Text(), nullable=False),
        sa.Column("id_value", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "id_system IN ('SEC_CIK')",
            name="id_system_vocabulary",
        ),
        sa.CheckConstraint(
            f"char_length(btrim(id_value, {_BLANK})) > 0",
            name="id_value_not_blank",
        ),
        sa.ForeignKeyConstraint(
            ["issuer_id"],
            ["instruments.issuers.id"],
            name="fk_issuer_identifiers_issuer_id_issuers",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_issuer_identifiers"),
        sa.UniqueConstraint(
            "id_system",
            "id_value",
            name="uq_issuer_identifiers_system_value",
        ),
        sa.UniqueConstraint(
            "issuer_id",
            "id_system",
            name="uq_issuer_identifiers_issuer_system",
        ),
        schema="instruments",
    )
    op.create_index(
        "ix_issuer_identifiers_issuer_id",
        "issuer_identifiers",
        ["issuer_id"],
        schema="instruments",
    )

    op.create_table(
        "issuer_instrument_links",
        sa.Column("issuer_id", sa.Uuid(), nullable=False),
        sa.Column("instrument_id", sa.Uuid(), nullable=False),
        sa.Column(
            "confirmation_state",
            sa.Text(),
            server_default=sa.text("'PENDING'"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "confirmation_state IN ('PENDING', 'CONFIRMED')",
            name="confirmation_state_vocabulary",
        ),
        sa.ForeignKeyConstraint(
            ["issuer_id"],
            ["instruments.issuers.id"],
            name="fk_issuer_instrument_links_issuer_id_issuers",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["instrument_id"],
            ["instruments.instruments.id"],
            name="fk_issuer_instrument_links_instrument_id_instruments",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint(
            "issuer_id",
            "instrument_id",
            name="pk_issuer_instrument_links",
        ),
        schema="instruments",
    )
    op.create_index(
        "ix_issuer_instrument_links_instrument_id",
        "issuer_instrument_links",
        ["instrument_id"],
        schema="instruments",
    )


def downgrade() -> None:
    """Drop issuer identity tables."""
    op.drop_index(
        "ix_issuer_instrument_links_instrument_id",
        table_name="issuer_instrument_links",
        schema="instruments",
    )
    op.drop_table("issuer_instrument_links", schema="instruments")
    op.drop_index(
        "ix_issuer_identifiers_issuer_id",
        table_name="issuer_identifiers",
        schema="instruments",
    )
    op.drop_table("issuer_identifiers", schema="instruments")
    op.drop_table("issuers", schema="instruments")
