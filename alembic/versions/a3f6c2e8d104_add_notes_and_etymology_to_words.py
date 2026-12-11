"""add notes and etymology to words

Revision ID: a3f6c2e8d104
Revises: b7d4e1a9c3f2
Create Date: 2026-12-08 10:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "a3f6c2e8d104"
down_revision: str | Sequence[str] | None = "b7d4e1a9c3f2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column("words", sa.Column("notes", sa.String(), nullable=True))
    op.add_column("words", sa.Column("etymology", sa.String(), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("words", "etymology")
    op.drop_column("words", "notes")
