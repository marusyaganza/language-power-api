"""Queries on the words tables. Never commits; callers own the transaction."""

from datetime import date

from sqlalchemy import Row, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from core.count_kind import CountKind
from words.models import DailySearchCount, SearchCount, Word
from words.schemas import SortOrder, VocabularySortBy

# Order used for each sort field when the caller does not choose one.
_DEFAULT_ORDER = {
    VocabularySortBy.name: SortOrder.asc,
    VocabularySortBy.created_at: SortOrder.desc,
}


async def get_saved_uuids(db: AsyncSession, user_id: int, uuids: list[str]) -> set[str]:
    if not uuids:
        return set()
    rows = await db.scalars(select(Word.uuid).where(Word.user_id == user_id, Word.uuid.in_(uuids)))
    return set(rows.all())


async def get_vocabulary(
    db: AsyncSession,
    user_id: int,
    *,
    language: str,
    query: str | None = None,
    page: int = 1,
    page_size: int = 5,
    sort_by: VocabularySortBy = VocabularySortBy.created_at,
    sort_order: SortOrder | None = None,
) -> tuple[list[Word], int]:
    stmt = select(Word).where(Word.user_id == user_id, Word.language == language)

    if query:
        # Case-insensitive substring match. `autoescape` makes "%" and "_" in
        # the query plain characters, not LIKE wildcards.
        stmt = stmt.where(Word.name.icontains(query, autoescape=True))

    total = await db.scalar(select(func.count()).select_from(stmt.subquery())) or 0

    column = Word.name if sort_by == VocabularySortBy.name else Word.created_at
    order = sort_order or _DEFAULT_ORDER[sort_by]
    stmt = stmt.order_by(column.asc() if order == SortOrder.asc else column.desc())

    # Callers serialize `examples`, and an async session cannot lazy-load them.
    items = await db.scalars(stmt.options(selectinload(Word.examples)).offset((page - 1) * page_size).limit(page_size))
    return list(items.all()), total


async def get_word(db: AsyncSession, user_id: int, word_id: int) -> Word | None:
    """One of the user's words with its examples, or None (also if it belongs to another user)."""
    stmt = select(Word).where(Word.id == word_id)
    # Callers serialize `examples`, and an async session cannot lazy-load them.
    return await db.scalar(stmt.options(selectinload(Word.examples)))


async def get_img_url(db: AsyncSession, user_id: int, word_id: int) -> str | None:
    """The image of one of the user's words; None if it has none, doesn't exist or isn't theirs."""
    return await db.scalar(select(Word.img_url).where(Word.id == word_id, Word.user_id == user_id))


async def get_images_for_meaning(
    db: AsyncSession, user_id: int, meaning: str, *, exclude_img_url: str | None, limit: int
) -> list[Row[tuple[int, str]]]:
    """(word id, img_url) of the user's images picked for `meaning`, each image once, newest word first.

    A word with `img_meaning` always has an `img_url`: changing or removing
    the image clears the meaning (words/service.py).
    """
    conditions = [Word.user_id == user_id, Word.img_meaning == meaning]
    if exclude_img_url is not None:
        conditions.append(Word.img_url != exclude_img_url)
    # One row per image: its newest word (DISTINCT ON keeps the first row of each img_url).
    newest = (
        select(Word.id, Word.img_url, Word.created_at)
        .where(*conditions)
        .distinct(Word.img_url)
        .order_by(Word.img_url, Word.created_at.desc(), Word.id.desc())
        .subquery()
    )
    rows = await db.execute(
        select(newest.c.id, newest.c.img_url).order_by(newest.c.created_at.desc(), newest.c.id.desc()).limit(limit)
    )
    return list(rows.all())


async def get_word_ids(
    db: AsyncSession,
    user_id: int,
    language: str,
    *,
    requires_audio: bool,
    requires_image: bool,
    requires_gender: bool,
) -> list[int]:
    stmt = select(Word.id).where(Word.user_id == user_id, Word.language == language)
    if requires_audio:
        stmt = stmt.where(Word.audio_url.is_not(None))
    if requires_image:
        stmt = stmt.where(Word.img_url.is_not(None))
    if requires_gender:
        stmt = stmt.where(Word.gender.is_not(None))
    result = await db.scalars(stmt)
    return list(result.all())


async def get_word_summary_rows(
    db: AsyncSession, user_id: int, word_ids: list[int]
) -> list[Row[tuple[int, str, list[str], list[str]]]]:
    """(id, name, stems, defs) of the user's words with these ids."""
    if not word_ids:
        return []
    rows = await db.execute(
        select(Word.id, Word.name, Word.stems, Word.defs).where(Word.user_id == user_id, Word.id.in_(word_ids))
    )
    return list(rows.all())


async def get_words_by_ids(db: AsyncSession, user_id: int, word_ids: list[int]) -> list[Word]:
    """The user's words with these ids, with their examples."""
    if not word_ids:
        return []
    result = await db.scalars(
        select(Word).options(selectinload(Word.examples)).where(Word.user_id == user_id, Word.id.in_(word_ids))
    )
    return list(result.all())


async def get_word_names(db: AsyncSession, user_id: int, language: str) -> list[str]:
    """The distinct names of the user's words in `language`, sorted."""
    result = await db.scalars(
        select(Word.name).where(Word.user_id == user_id, Word.language == language).distinct().order_by(Word.name)
    )
    return list(result.all())


async def count_words(db: AsyncSession, user_id: int) -> int:
    """How many words the user has saved, in all languages."""
    return await db.scalar(select(func.count()).select_from(Word).where(Word.user_id == user_id)) or 0


async def add_count(db: AsyncSession, user_id: int, kind: CountKind, language: str, *, limit: int) -> int | None:
    """Count one use of `kind` by the user in `language`, unless `limit` is reached.

    Returns the new count, or None if the count was already `limit` (then
    nothing changes). One statement, so two requests at once can't both pass.
    """
    stmt = (
        insert(SearchCount)
        .values(user_id=user_id, kind=kind, language=language, count=1)
        .on_conflict_do_update(
            index_elements=[SearchCount.user_id, SearchCount.kind, SearchCount.language],
            set_={"count": SearchCount.count + 1},
            where=SearchCount.count < limit,
        )
        .returning(SearchCount.count)
    )
    return await db.scalar(stmt)


async def add_daily_count(db: AsyncSession, day: date, kind: CountKind, language: str, *, limit: int) -> int | None:
    """Count one use of `kind` in `language` on `day`, unless `limit` is reached; like `add_count`."""
    stmt = (
        insert(DailySearchCount)
        .values(day=day, kind=kind, language=language, count=1)
        .on_conflict_do_update(
            index_elements=[DailySearchCount.day, DailySearchCount.kind, DailySearchCount.language],
            set_={"count": DailySearchCount.count + 1},
            where=DailySearchCount.count < limit,
        )
        .returning(DailySearchCount.count)
    )
    return await db.scalar(stmt)


async def remove_count(db: AsyncSession, user_id: int, kind: CountKind, language: str) -> None:
    """Take back one use counted by `add_count`."""
    await db.execute(
        update(SearchCount)
        .where(
            SearchCount.user_id == user_id,
            SearchCount.kind == kind,
            SearchCount.language == language,
            SearchCount.count > 0,
        )
        .values(count=SearchCount.count - 1)
    )


async def remove_daily_count(db: AsyncSession, day: date, kind: CountKind, language: str) -> None:
    """Take back one use counted by `add_daily_count`."""
    await db.execute(
        update(DailySearchCount)
        .where(
            DailySearchCount.day == day,
            DailySearchCount.kind == kind,
            DailySearchCount.language == language,
            DailySearchCount.count > 0,
        )
        .values(count=DailySearchCount.count - 1)
    )


async def get_counts(db: AsyncSession, user_id: int, kind: CountKind) -> dict[str, int]:
    """The user's count of `kind` per language; languages never used are missing."""
    rows = await db.execute(
        select(SearchCount.language, SearchCount.count).where(SearchCount.user_id == user_id, SearchCount.kind == kind)
    )
    return {row.language: row.count for row in rows}
