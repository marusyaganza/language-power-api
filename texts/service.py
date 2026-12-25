"""Texts to read and learn words from: the rules between the routes and the database.

Domain errors only; `texts.router` turns them into HTTP statuses. Functions
that change data commit before returning.
"""

from sqlalchemy import Row
from sqlalchemy.ext.asyncio import AsyncSession

from core.language import Language
from texts import repository
from texts.models import Text
from texts.schemas import TextCreate, TextUpdate


class TextsError(Exception):
    """Base of the errors below. The message is safe to show."""


class TextNotFoundError(TextsError):
    """The user has no text with this id (it may be another user's)."""


async def list_texts(db: AsyncSession, user_id: int, *, language: Language | None = None) -> list[Row]:
    """The user's texts, newest first, in one language or all of them; without their bodies."""
    return await repository.list_summaries(db, user_id, language=language)


async def create_text(db: AsyncSession, user_id: int, payload: TextCreate) -> Text:
    text = Text(user_id=user_id, language=payload.language, title=payload.title, body=payload.body)
    db.add(text)
    await db.commit()
    # No refresh: the id and dates come back from the INSERT.
    return text


async def get_text(db: AsyncSession, user_id: int, text_id: int) -> Text:
    """Raises: TextNotFoundError: no such text, or it belongs to another user."""
    text = await repository.get_text(db, user_id, text_id)
    if text is None:
        raise TextNotFoundError("Text not found")
    return text


async def update_text(db: AsyncSession, user_id: int, text_id: int, payload: TextUpdate) -> Text:
    """Change the title, the body or both; fields left out of `payload` are unchanged.

    Raises: TextNotFoundError, as `get_text`.
    """
    text = await get_text(db, user_id, text_id)
    for name, value in payload.model_dump(exclude_unset=True).items():
        setattr(text, name, value)
    await db.commit()
    # updated_at comes back from the UPDATE (`eager_defaults`).
    return text


async def delete_text(db: AsyncSession, user_id: int, text_id: int) -> None:
    """Delete one of the user's texts. Words saved from it stay in the vocabulary.

    Raises: TextNotFoundError, as `get_text`.
    """
    text = await get_text(db, user_id, text_id)
    await db.delete(text)
    await db.commit()
