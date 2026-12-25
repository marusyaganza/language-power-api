"""add texts

Revision ID: 3d9b6f0e2c71
Revises: 66fa3cda105b
Create Date: 2026-12-24 10:00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "3d9b6f0e2c71"
down_revision: str | Sequence[str] | None = "66fa3cda105b"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "texts",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("language", sa.String(), nullable=False),
        sa.Column("title", sa.String(), nullable=True),
        sa.Column("body", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_texts_user_id_language_created_at", "texts", ["user_id", "language", "created_at"])


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index("ix_texts_user_id_language_created_at", table_name="texts")
    op.drop_table("texts")
