"""add kind to search counts

Revision ID: 66fa3cda105b
Revises: c81d5f7a2e36
Create Date: 2026-12-20 05:15:42

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "66fa3cda105b"
down_revision: str | Sequence[str] | None = "c81d5f7a2e36"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = {"search_counts": "user_id", "daily_search_counts": "day"}


def upgrade() -> None:
    """Upgrade schema.

    The count tables count generated examples too (`core.count_kind`). Existing
    rows are searches. The default only fills them: the app always names the kind.
    """
    for table, owner in TABLES.items():
        op.add_column(table, sa.Column("kind", sa.String(), nullable=False, server_default="search"))
        op.alter_column(table, "kind", server_default=None)
        op.drop_constraint(f"{table}_pkey", table, type_="primary")
        op.create_primary_key(f"{table}_pkey", table, [owner, "kind", "language"])


def downgrade() -> None:
    """Downgrade schema: counts of anything but searches are lost."""
    for table, owner in TABLES.items():
        op.execute(sa.text(f"DELETE FROM {table} WHERE kind <> 'search'"))
        op.drop_constraint(f"{table}_pkey", table, type_="primary")
        op.create_primary_key(f"{table}_pkey", table, [owner, "language"])
        op.drop_column(table, "kind")
