"""Queries on the texts table. Never commits; callers own the transaction."""

from sqlalchemy import Row, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from texts.models import Text
from texts.schemas import PREVIEW_LENGTH


async def list_summaries(db: AsyncSession, user_id: int, *, language: str | None = None) -> list[Row]:
    """The user's texts, newest first, with the start and length of each body instead of the body.

    Worked out by PostgreSQL, so a list of long texts never loads their bodies.
    """
    stmt = select(
        Text.id,
        Text.title,
        func.left(Text.body, PREVIEW_LENGTH).label("preview"),
        Text.language,
        func.char_length(Text.body).label("length"),
        Text.created_at,
        Text.updated_at,
    ).where(Text.user_id == user_id)
    if language is not None:
        stmt = stmt.where(Text.language == language)
    rows = await db.execute(stmt.order_by(Text.created_at.desc(), Text.id.desc()))
    return list(rows.all())


async def get_text(db: AsyncSession, user_id: int, text_id: int) -> Text | None:
    """One of the user's texts, or None (also if it belongs to another user)."""
    return await db.scalar(select(Text).where(Text.id == text_id, Text.user_id == user_id))
