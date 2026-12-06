"""annotation status ready + datasets.review_mode

Revision ID: 20261206_0032
Revises: 20261204_0031
Create Date: 2026-12-06
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261206_0032"
down_revision: Union[str, None] = "20261204_0031"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        "UPDATE annotations SET status = 'ready' WHERE status = 'submitted'"
    )
    op.execute(
        "COMMENT ON COLUMN annotations.status IS "
        "'draft | in_review | ready；发版只认 ready；历史 submitted 已迁为 ready'"
    )
    op.add_column(
        "datasets",
        sa.Column(
            "review_mode",
            sa.String(length=32),
            nullable=False,
            server_default="off",
            comment="off | on；off 交本张→ready，on→in_review 待 owner 通过",
        ),
    )
    op.execute(
        "COMMENT ON COLUMN datasets.review_mode IS "
        "'off | on；off 交本张→ready，on→in_review 待 owner 通过'"
    )


def downgrade() -> None:
    op.drop_column("datasets", "review_mode")
    op.execute(
        "UPDATE annotations SET status = 'submitted' WHERE status = 'ready'"
    )
    op.execute(
        "UPDATE annotations SET status = 'draft' WHERE status = 'in_review'"
    )
    op.execute(
        "COMMENT ON COLUMN annotations.status IS 'draft | submitted'"
    )
