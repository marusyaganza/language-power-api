"""add img_meaning to words

Revision ID: b7d4e1a9c3f2
Revises: 7e1e2a6cfad0
Create Date: 2026-12-03 12:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "b7d4e1a9c3f2"
down_revision: str | Sequence[str] | None = "7e1e2a6cfad0"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema.

    The meaning an image was picked for, so the picker can offer it again for
    the user's other words of the same meaning ("Used before"). Not
    backfilled: images saved before this stay out of "Used before" until
    they're picked again.
    """
    op.add_column("words", sa.Column("img_meaning", sa.String(), nullable=True))
    op.create_index("ix_words_user_id_img_meaning", "words", ["user_id", "img_meaning"], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index("ix_words_user_id_img_meaning", table_name="words")
    op.drop_column("words", "img_meaning")
