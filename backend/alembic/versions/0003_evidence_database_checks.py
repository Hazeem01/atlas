"""Evidence database CHECK constraints (persistence integrity only).

Revision ID: 0003_evidence_database_checks
Revises: 0002_stage2_research_foundation
Create Date: 2026-09-11

Adds CHECK constraints on ``evidence.evidence`` only. No new columns, tables,
or product concepts. Does not authorise SEC/EDGAR, Stage 13, or source_documents.

Constraint ``name`` arguments are short tokens; Alembic applies the project
naming convention ``ck_%(table_name)s_%(constraint_name)s`` to produce the
final PostgreSQL names (e.g. ``ck_evidence_source_not_blank``).
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0003_evidence_database_checks"
down_revision: str | None = "0002_stage2_research_foundation"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Trim ordinary ASCII whitespace so blank-field CHECKs match domain intent
# (empty / whitespace-only), not only space characters.
_BLANK = r"E' \t\n\r'"


def upgrade() -> None:
    """Add Evidence-only CHECK constraints."""
    op.create_check_constraint(
        "source_not_blank",
        "evidence",
        f"char_length(btrim(source, {_BLANK})) > 0",
        schema="evidence",
    )
    op.create_check_constraint(
        "source_type_not_blank",
        "evidence",
        f"char_length(btrim(source_type, {_BLANK})) > 0",
        schema="evidence",
    )
    op.create_check_constraint(
        "claim_excerpt_not_blank",
        "evidence",
        f"char_length(btrim(claim_excerpt, {_BLANK})) > 0",
        schema="evidence",
    )
    op.create_check_constraint(
        "source_url_not_blank",
        "evidence",
        f"source_url IS NULL OR char_length(btrim(source_url, {_BLANK})) > 0",
        schema="evidence",
    )
    op.create_check_constraint(
        "source_published_at_not_after_capture",
        "evidence",
        "source_published_at IS NULL OR source_published_at <= captured_at",
        schema="evidence",
    )


def downgrade() -> None:
    """Drop Evidence CHECK constraints added by this revision."""
    op.drop_constraint(
        "source_published_at_not_after_capture",
        "evidence",
        schema="evidence",
        type_="check",
    )
    op.drop_constraint(
        "source_url_not_blank",
        "evidence",
        schema="evidence",
        type_="check",
    )
    op.drop_constraint(
        "claim_excerpt_not_blank",
        "evidence",
        schema="evidence",
        type_="check",
    )
    op.drop_constraint(
        "source_type_not_blank",
        "evidence",
        schema="evidence",
        type_="check",
    )
    op.drop_constraint(
        "source_not_blank",
        "evidence",
        schema="evidence",
        type_="check",
    )
