"""Source document identity and optional Evidence FK.

Revision ID: 0005_source_documents
Revises: 0004_issuer_identity
Create Date: 2026-09-11

Additive only. Establishes Atlas-owned source-document identity and provenance
metadata for future SEC/filing ingestion. Does not authorise SEC/EDGAR network
access, raw storage, parsed sections, fundamental_facts, or a public API.

Constraint ``name`` arguments for CHECKs are short tokens; Alembic applies the
project naming convention ``ck_%(table_name)s_%(constraint_name)s`` (same
pattern as migrations ``0003`` / ``0004``).
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0005_source_documents"
down_revision: str | None = "0004_issuer_identity"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_BLANK = r"E' \t\n\r'"


def upgrade() -> None:
    """Create source_documents and optional Evidence → document FK."""
    op.create_table(
        "source_documents",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("issuer_id", sa.Uuid(), nullable=False),
        sa.Column("source_system", sa.Text(), nullable=False),
        sa.Column("external_document_id", sa.Text(), nullable=False),
        sa.Column("document_type", sa.Text(), nullable=False),
        sa.Column("source_url", sa.Text(), nullable=True),
        sa.Column("source_published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("captured_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("amendment_of_external_id", sa.Text(), nullable=True),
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
            "source_system IN ('SEC_EDGAR')",
            name="source_system_vocabulary",
        ),
        sa.CheckConstraint(
            f"char_length(btrim(external_document_id, {_BLANK})) > 0",
            name="external_document_id_not_blank",
        ),
        sa.CheckConstraint(
            f"char_length(btrim(document_type, {_BLANK})) > 0",
            name="document_type_not_blank",
        ),
        sa.CheckConstraint(
            f"source_url IS NULL OR char_length(btrim(source_url, {_BLANK})) > 0",
            name="source_url_not_blank",
        ),
        sa.CheckConstraint(
            f"amendment_of_external_id IS NULL OR "
            f"char_length(btrim(amendment_of_external_id, {_BLANK})) > 0",
            name="amendment_of_external_id_not_blank",
        ),
        sa.CheckConstraint(
            "source_published_at IS NULL OR source_published_at <= captured_at",
            name="source_published_at_not_after_capture",
        ),
        sa.ForeignKeyConstraint(
            ["issuer_id"],
            ["instruments.issuers.id"],
            name="fk_source_documents_issuer_id_issuers",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_source_documents"),
        sa.UniqueConstraint(
            "source_system",
            "external_document_id",
            name="uq_source_documents_system_external_id",
        ),
        schema="research",
    )
    op.create_index(
        "ix_source_documents_issuer_id",
        "source_documents",
        ["issuer_id"],
        schema="research",
    )

    op.add_column(
        "evidence",
        sa.Column("source_document_id", sa.Uuid(), nullable=True),
        schema="evidence",
    )
    op.create_foreign_key(
        "fk_evidence_source_document_id_source_documents",
        "evidence",
        "source_documents",
        ["source_document_id"],
        ["id"],
        source_schema="evidence",
        referent_schema="research",
        ondelete="RESTRICT",
    )
    op.create_index(
        "ix_evidence_source_document_id",
        "evidence",
        ["source_document_id"],
        schema="evidence",
    )


def downgrade() -> None:
    """Drop Evidence FK and source_documents table."""
    op.drop_index(
        "ix_evidence_source_document_id",
        table_name="evidence",
        schema="evidence",
    )
    op.drop_constraint(
        "fk_evidence_source_document_id_source_documents",
        "evidence",
        schema="evidence",
        type_="foreignkey",
    )
    op.drop_column("evidence", "source_document_id", schema="evidence")
    op.drop_index(
        "ix_source_documents_issuer_id",
        table_name="source_documents",
        schema="research",
    )
    op.drop_table("source_documents", schema="research")
