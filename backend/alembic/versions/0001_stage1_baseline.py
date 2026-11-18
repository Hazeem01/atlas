"""Stage 1 Alembic baseline.

Revision ID: 0001_stage1_baseline
Revises:
Create Date: 2026-08-27

Establishes the migration chain only. No product tables are created here.
v0.1 domain schema (users, instruments, portfolio, …) is Stage 2
(Tech Spec §6; Implementation Plan Stage 2).
"""

from __future__ import annotations

from collections.abc import Sequence

# revision identifiers, used by Alembic.
revision: str = "0001_stage1_baseline"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """No-op: Stage 1 does not introduce product schema."""
    pass


def downgrade() -> None:
    """No-op baseline downgrade."""
    pass
