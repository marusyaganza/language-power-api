"""add origin to krdict_entries

Revision ID: c81d5f7a2e36
Revises: a3f6c2e8d104
Create Date: 2026-12-10 12:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "c81d5f7a2e36"
down_revision: str | Sequence[str] | None = "a3f6c2e8d104"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema. Empty until the dictionary is imported again (dictionary/ko/README.md)."""
    op.add_column("krdict_entries", sa.Column("origin", sa.String(), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("krdict_entries", "origin")
