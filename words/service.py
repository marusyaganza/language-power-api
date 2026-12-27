"""The user's saved vocabulary, and the dictionary lookups that feed it.

This is the only part of `words` that other modules (the router, games) should
import from. Callers never touch the `Word` table directly.

Rules that apply to every function below:

* Everything is scoped to `user_id`. A word that exists but belongs to another
  user is reported exactly like a word that does not exist, so ids of other
  users' words cannot be probed.
* Functions that modify data commit before returning. Call them one at a time
  rather than as part of a larger transaction.
* Failures are raised as subclasses of `WordsError`. This module knows nothing
  about HTTP; the router decides how each error is presented.
* `db` must be an `AsyncSession`. An async session cannot lazy-load, so
  `Word.examples` is always loaded eagerly. Anything that returns a `Word`
  returns it with its examples already available.
* Nothing here knows about games. Filters are phrased in terms of what a word
  has (audio, image, gender), and callers decide which of those they need.
"""

import logging
import unicodedata
from dataclasses import dataclass
from datetime import date
from math import ceil

from psycopg.errors import UniqueViolation
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from audio import service as audio_service
from core import utc_day
from core.count_kind import CountKind
from core.language import Language
from core.media_storage import StorageError
from core.row_id import MAX_ROW_ID
from dictionary.base import DictionaryError
from dictionary.providers import PROVIDERS
from images import picks as image_picks
from images.meaning import image_meaning
from settings import settings
from words import repository
from words.models import Example, Word
from words.schemas import (
    SearchLimits,
    SortOrder,
    VocabularyPage,
    VocabularySortBy,
    WordCreate,
    WordOut,
    WordSearchResponse,
    WordUpdate,
)

logger = logging.getLogger(__name__)

# One save per dictionary entry per user (`UniqueConstraint(..., name=...)` in words/models.py).
WORD_UUID_UNIQUE_CONSTRAINT = "uq_user_word_uuid"

__all__ = [
    "WordsError",
    "UnsupportedLanguageError",
    "DefinitionNotFoundError",
    "DictionaryUnavailableError",
    "WordNotFoundError",
    "WordAlreadySavedError",
    "SearchLimitReachedError",
    "DailySearchLimitReachedError",
    "WordLimitReachedError",
    "CountLimitReachedError",
    "DailyCountLimitReachedError",
    "VOCABULARY_PAGE_SIZE",
    "search_words",
    "get_search_limits",
    "CountedUse",
    "count_use",
    "give_back_use",
    "uses_left",
    "save_word",
    "update_word",
    "delete_word",
    "get_vocabulary_page",
    "get_word_ids",
    "get_words_by_ids",
    "WordSummary",
    "get_word_summaries",
]

VOCABULARY_PAGE_SIZE = 10
USED_IMAGES_LIMIT = 3  # "Used before" images offered in the picker


# --------------------------------------------------------------------------- #
# Errors
# --------------------------------------------------------------------------- #


class WordsError(Exception):
    """Base class for every error this module raises on purpose."""


class UnsupportedLanguageError(WordsError):
    """No dictionary provider is configured for the requested language."""


class DefinitionNotFoundError(WordsError):
    """The dictionary has no entry at all for the searched text."""


class DictionaryUnavailableError(WordsError):
    """The dictionary could not be used right now; the search may work later."""


class WordNotFoundError(WordsError):
    """The user has no saved word with the given id."""


class WordAlreadySavedError(WordsError):
    """Saving the word violated a uniqueness constraint."""


class SearchLimitReachedError(WordsError):
    """The user has made all the dictionary searches their account allows in this language."""


class DailySearchLimitReachedError(WordsError):
    """Everyone together has made all of today's dictionary searches in this language.

    `retry_after` is the whole seconds until the next UTC day.
    """

    def __init__(self, retry_after: int):
        super().__init__("The demo's dictionary budget for today is used up; your saved words and games still work")
        self.retry_after = retry_after


class CountLimitReachedError(WordsError):
    """`count_use`: the user has used everything their account allows of one kind in a language.

    Callers raise their own error instead, with a message for the user.
    """


class DailyCountLimitReachedError(WordsError):
    """`count_use`: everyone together has used today's allowance of one kind in a language.

    `retry_after` is the whole seconds until the next UTC day. Callers raise
    their own error instead, with a message for the user.
    """

    def __init__(self, retry_after: int):
        super().__init__("Today's allowance is used up")
        self.retry_after = retry_after


class WordLimitReachedError(WordsError):
    """The user has saved as many words as an account may have."""


class AudioGenerationOffError(WordsError):
    """An `audio_token` was sent where audio generation is off."""


class GeneratedAudioExpiredError(WordsError):
    """The `audio_token` is unknown: it expired, or was never the user's."""


class GeneratedAudioMismatchError(WordsError):
    """The `audio_token`'s audio was generated for another word (other text or language)."""


class MediaStorageUnavailableError(WordsError):
    """The audio or image couldn't be stored right now; saving again may work."""


class ImageSearchOffError(WordsError):
    """An `img_pick` was sent where image search (or its source) is off."""


class PickedImageGoneError(WordsError):
    """The picked image isn't at its source anymore."""


class PickedImageUnavailableError(WordsError):
    """The picked image couldn't be fetched right now; saving again may work."""


# --------------------------------------------------------------------------- #
# The demo's counts: searches and generated examples
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class CountedUse:
    """A search or generated example counted against the limits: what to give back if it fails."""

    kind: CountKind
    language: str
    per_account: bool
    day: date | None  # the UTC day it was counted on, if the daily limit is set
    left: int | None  # what the user has left afterwards; None without a per-account limit


async def count_use(
    db: AsyncSession,
    user_id: int,
    kind: CountKind,
    language: str,
    *,
    per_account: int | None,
    per_day: int | None,
) -> CountedUse | None:
    """Count one use of `kind` against the limits that are set (None: no limit).

    Commits, so the counts' row locks aren't held while the dictionary or the
    AI is called, and rolls back if a limit refuses the use, so a refused one
    uses up nothing. Returns None where neither limit is set.

    Raises:
        CountLimitReachedError: the user has none left in `language`.
        DailyCountLimitReachedError: today's are used up in `language`, for everyone.
    """
    if per_account is None and per_day is None:
        return None

    left = day = None
    if per_account is not None:
        count = await repository.add_count(db, user_id, kind, language, limit=per_account)
        if count is None:
            raise CountLimitReachedError(f"No {kind} left in {language}")
        left = per_account - count
    if per_day is not None:
        now = utc_day.now()
        day = now.date()
        if await repository.add_daily_count(db, day, kind, language, limit=per_day) is None:
            await db.rollback()  # the user's own count goes back too
            raise DailyCountLimitReachedError(retry_after=utc_day.seconds_until_next_day(now))
    await db.commit()
    return CountedUse(kind=kind, language=language, per_account=per_account is not None, day=day, left=left)


async def give_back_use(db: AsyncSession, user_id: int, counted: CountedUse) -> None:
    """Uncount a use that failed (the dictionary or the AI didn't answer), on the day it was counted.

    Its own commit: the count was committed before the call. If that fails,
    the use stays counted; the call's error is what the user is told about,
    not this one.
    """
    try:
        if counted.per_account:
            await repository.remove_count(db, user_id, counted.kind, counted.language)
        if counted.day is not None:
            await repository.remove_daily_count(db, counted.day, counted.kind, counted.language)
        await db.commit()
    except SQLAlchemyError:
        await db.rollback()
        logger.warning(
            "Couldn't give back a failed %s for user_id=%s, language=%s", counted.kind, user_id, counted.language
        )


async def uses_left(db: AsyncSession, user_id: int, kind: CountKind, limit: int | None) -> dict[Language, int | None]:
    """What the user has left of `kind` in each language offered, with `limit` per language (None: no limit)."""
    languages = settings.enabled_languages
    if limit is None:
        return {language: None for language in languages}
    counts = await repository.get_counts(db, user_id, kind)
    return {language: max(limit - counts.get(language, 0), 0) for language in languages}


# --------------------------------------------------------------------------- #
# Dictionary search
# --------------------------------------------------------------------------- #


async def search_words(db: AsyncSession, user_id: int, *, query: str, language: str) -> WordSearchResponse:
    """Look `query` up in the dictionary for `language`.

    Words named exactly `query` come first, the rest in the dictionary's
    order: MW is searched without accents, so "año" would otherwise follow
    "ano". Each returned word has `saved=True` if the user already has a saved word
    with the same dictionary uuid. Words the dictionary returns without a uuid
    are never marked as saved.

    A response that contains no words but spelling suggestions, or (with
    mocks on) the queries that have mock data, is a normal result and is
    returned unchanged.

    With search limits set (`settings.searches_per_language`,
    `settings.daily_searches_per_language`), the search is counted and
    committed before the dictionary is called: every search that reaches the
    dictionary counts, whatever it returns, and a refused one doesn't. A search
    the dictionary fails to answer is given back.
    `searches_left` is what the user has left in `language` afterwards (None
    without a per-account limit).

    Raises:
        UnsupportedLanguageError: there is no provider for `language`.
        SearchLimitReachedError: the user has no searches left in `language`.
        DailySearchLimitReachedError: today's searches in `language` are used up.
        DefinitionNotFoundError: the dictionary returned nothing at all.
        DictionaryUnavailableError: the dictionary failed (unreachable, timed
            out, or an error response). The cause is logged, not returned, and
            the search doesn't count.
    """
    provider = PROVIDERS.get(language)
    if provider is None:
        raise UnsupportedLanguageError(f"Unsupported language: {language}")
    counted = await _count_search(db, user_id, language)
    searches_left = counted.left if counted else None

    try:
        results = await provider.fetch(query)
    except DictionaryError as exc:
        logger.warning("Dictionary lookup failed for language=%s: %s", language, exc)
        if counted:
            await give_back_use(db, user_id, counted)
        raise DictionaryUnavailableError("Dictionary is unavailable, try again later") from exc
    if results.is_empty:
        raise DefinitionNotFoundError("Word not found")
    if not results.words:
        return WordSearchResponse(
            words=[],
            suggestions=results.suggestions,
            mock_queries=results.mock_queries,
            searches_left=searches_left,
        )

    uuids = [w.uuid for w in results.words if w.uuid]
    saved_uuids = await repository.get_saved_uuids(db, user_id, uuids)
    words = [WordOut.model_validate(w).model_copy(update={"saved": w.uuid in saved_uuids}) for w in results.words]
    searched = _comparable(query)
    words.sort(key=lambda w: _comparable(w.name) != searched)  # stable: ties keep their order
    return WordSearchResponse(words=words, searches_left=searches_left)


async def get_search_limits(db: AsyncSession, user_id: int) -> SearchLimits:
    """The per-account search limit, and how many searches the user has left in each language offered.

    Without a limit (`settings.searches_per_language` unset), both are None.
    """
    limit = settings.searches_per_language
    return SearchLimits(limit=limit, searches_left=await uses_left(db, user_id, CountKind.SEARCH, limit))


_LANGUAGE_NAMES = {Language.EN: "English", Language.ES: "Spanish", Language.KO: "Korean"}


async def _count_search(db: AsyncSession, user_id: int, language: str) -> CountedUse | None:
    """Count a search against the search limits (`count_use`), with the search errors.

    Raises:
        SearchLimitReachedError: the user has no searches left in `language`.
        DailySearchLimitReachedError: today's searches in `language` are used up.
    """
    per_account = settings.searches_per_language
    try:
        return await count_use(
            db,
            user_id,
            CountKind.SEARCH,
            language,
            per_account=per_account,
            per_day=settings.daily_searches_per_language,
        )
    except CountLimitReachedError as exc:
        raise SearchLimitReachedError(
            f"You've used your {per_account} {_LANGUAGE_NAMES[language]} searches in this demo"
        ) from exc
    except DailyCountLimitReachedError as exc:
        raise DailySearchLimitReachedError(retry_after=exc.retry_after) from exc


# --------------------------------------------------------------------------- #
# Saved vocabulary: writes
# --------------------------------------------------------------------------- #


async def save_word(db: AsyncSession, user_id: int, payload: WordCreate) -> Word:
    """Add `payload` to the user's vocabulary and return the stored word.

    Raises:
        WordLimitReachedError: the user already has `settings.max_words_per_user`
            words. A race of two saves can go one word over, which is fine.
        WordAlreadySavedError: the user already saved this dictionary entry
            (same `uuid`). Nothing is stored and the session is rolled back.
            Any other database error is raised unchanged, after the rollback.
    """
    limit = settings.max_words_per_user
    if limit is not None and await repository.count_words(db, user_id) >= limit:
        raise WordLimitReachedError(f"You can save up to {limit} words in this demo")
    word = Word(
        user_id=user_id,
        uuid=payload.uuid,
        name=payload.name,
        language=payload.language,
        stems=payload.stems,
        defs=payload.defs,
        fl=payload.fl,
        audio_url=payload.audio_url,
        transcription=payload.transcription,
        img_url=payload.img_url,
        img_desc=payload.img_desc,
        gender=payload.gender,
        offensive=payload.offensive,
        notes=payload.notes,
        etymology=payload.etymology,
        examples=_to_examples(payload.examples),
    )
    db.add(word)
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        if isinstance(exc.orig, UniqueViolation) and exc.orig.diag.constraint_name == WORD_UUID_UNIQUE_CONSTRAINT:
            raise WordAlreadySavedError("Word already saved") from exc
        raise
    # No refresh: it would expire `examples` and the router would then
    # lazy-load them. The id and created_at come back from the INSERT.
    return word


async def update_word(db: AsyncSession, user_id: int, word_id: int, payload: WordUpdate) -> Word:
    """Apply a partial edit to one of the user's saved words.

    Only `defs`, `audio_url`, `img_url`, `img_desc`, `notes`, `etymology` and
    `examples` can be edited. A field missing from the request is left
    unchanged. Sent as null (or an empty string), `audio_url`, `img_url`,
    `img_desc`, `notes` and `etymology` are cleared,
    while `defs` and `examples` are left unchanged: a word always has
    definitions. `examples`, when given, replaces the whole list (an empty
    list removes every example).

    Changing `img_url` without sending `img_desc` clears the old description,
    which described the previous image.

    `audio_token` (from POST /audio/generate) makes that audio the word's own:
    it's uploaded to the media storage, and its URL becomes `audio_url`. The
    upload happens before the commit, so a failed save leaves at most an
    unused file; the token is let go only once the word is saved, so a failed
    save can be sent again.

    `img_pick` (an image from GET /images/search) works the same way: the
    image is looked up again at its source, downloaded, converted and stored,
    and its URL becomes `img_url`, also before the commit. A pick with source
    "used" (from GET /images/suggestions) copies the `img_url` of another of
    the user's words instead: nothing is downloaded or stored.

    A picked image is filed under the word's meaning (`img_meaning`, computed
    after the new `defs`), so the picker can offer it for the user's other
    words of the same meaning. A typed or removed `img_url` has no meaning.

    Raises:
        WordNotFoundError: the user has no saved word with this id.
        AudioGenerationOffError: `audio_token` sent where audio generation is off.
        GeneratedAudioExpiredError: the token is unknown (expired, or not the user's).
        GeneratedAudioMismatchError: the token's audio is for another word.
        ImageSearchOffError: `img_pick` sent where its source isn't offered.
        PickedImageGoneError: the picked image is gone from its source, or
            the "used" word isn't the user's or has no image anymore.
        PickedImageUnavailableError: the picked image couldn't be fetched.
        MediaStorageUnavailableError: the audio or image couldn't be uploaded.
    """
    word = await _get_owned_word(db, user_id, word_id)
    sent = payload.model_fields_set
    # First, before the word is touched: an audio token or image pick that
    # can't be used fails the whole edit, with nothing changed.
    generated_audio_url = None
    if payload.audio_token is not None:
        generated_audio_url = await _store_generated_audio(user_id, word, payload.audio_token)
    picked_img_url = None
    if payload.img_pick is not None and payload.img_pick.source == "used":
        picked_img_url = await _used_img_url(db, user_id, payload.img_pick.id)
    elif payload.img_pick is not None:
        picked_img_url = await _store_picked_image(word, payload.img_pick.source, payload.img_pick.id)

    if payload.defs is not None:
        word.defs = payload.defs
    if generated_audio_url is not None:
        word.audio_url = generated_audio_url
    elif "audio_url" in sent:
        word.audio_url = payload.audio_url
    if picked_img_url is not None:
        _set_img_url(word, picked_img_url, img_desc_sent="img_desc" in sent)
        word.img_meaning = image_meaning(word.language, word.name, word.defs) or None
    elif "img_url" in sent:
        _set_img_url(word, payload.img_url, img_desc_sent="img_desc" in sent)
    if "img_desc" in sent:
        word.img_desc = payload.img_desc
    if "notes" in sent:
        word.notes = payload.notes
    if "etymology" in sent:
        word.etymology = payload.etymology
    if payload.examples is not None:
        # The old rows are deleted by cascade="all, delete-orphan" on
        # Word.examples (models.py), so reassigning the list is enough.
        word.examples = _to_examples(payload.examples)

    await db.commit()
    if payload.audio_token is not None:
        await audio_service.discard_generation(user_id, payload.audio_token)
    return word


async def _store_generated_audio(user_id: int, word: Word, token: str) -> str:
    """Upload the user's generation held under `token` for `word`; return its URL."""
    if not settings.audio_engines:
        raise AudioGenerationOffError("Audio generation isn't available")
    held = await audio_service.held_generation(user_id, token)
    if held is None:
        raise GeneratedAudioExpiredError("The generated audio expired, generate it again")
    if held.meta["language"] != word.language or held.meta["text"] != word.name.strip():
        raise GeneratedAudioMismatchError("This audio was generated for another word")
    try:
        return await audio_service.store_generation(held)
    except StorageError as exc:
        logger.warning("Storing generated audio failed for word_id=%s: %s", word.id, exc)
        raise MediaStorageUnavailableError("The audio couldn't be stored, try saving again") from exc


def _set_img_url(word: Word, img_url: str | None, *, img_desc_sent: bool) -> None:
    """A new image clears the old description (unless a new one is sent with it) and meaning."""
    if img_url != word.img_url:
        word.img_url = img_url
        word.img_meaning = None
        if not img_desc_sent:
            word.img_desc = None


async def _used_img_url(db: AsyncSession, user_id: int, word_id: str) -> str:
    """The image of the user's word `word_id`, to reuse ("Used before")."""
    img_url = None
    if word_id.isascii() and word_id.isdigit() and int(word_id) <= MAX_ROW_ID:
        img_url = await repository.get_img_url(db, user_id, int(word_id))
    if img_url is None:
        raise PickedImageGoneError("That image isn't saved with your words anymore, pick another")
    return img_url


async def images_for_meaning(db: AsyncSession, user_id: int, word: Word, meaning: str) -> list[tuple[int, str]]:
    """(word id, img_url) of up to 3 images the user picked for `meaning`, newest first.

    Leaves out the image `word` already has (and so `word` itself). "" means
    no meaning: nothing.
    """
    if not meaning:
        return []
    rows = await repository.get_images_for_meaning(
        db, user_id, meaning, exclude_img_url=word.img_url, limit=USED_IMAGES_LIMIT
    )
    return [(row.id, row.img_url) for row in rows]


async def _store_picked_image(word: Word, source: str, image_id: str) -> str:
    """Store the image picked for `word`; return its URL."""
    try:
        return await image_picks.store_pick(source, image_id)
    except image_picks.ImageSearchOffError as exc:
        raise ImageSearchOffError(str(exc)) from exc
    except image_picks.PickedImageGoneError as exc:
        raise PickedImageGoneError(str(exc)) from exc
    except image_picks.PickedImageUnavailableError as exc:
        raise PickedImageUnavailableError(str(exc)) from exc
    except StorageError as exc:
        logger.warning("Storing a picked image failed for word_id=%s: %s", word.id, exc)
        raise MediaStorageUnavailableError("The image couldn't be stored, try saving again") from exc


async def delete_word(db: AsyncSession, user_id: int, word_id: int) -> None:
    """Delete one of the user's saved words, including its examples.

    Raises:
        WordNotFoundError: the user has no saved word with this id.
    """
    word = await _get_owned_word(db, user_id, word_id)
    await db.delete(word)
    await db.commit()


# --------------------------------------------------------------------------- #
# Saved vocabulary: reads
# --------------------------------------------------------------------------- #


async def get_word_names(db: AsyncSession, user_id: int, language: str) -> list[str]:
    """The names of the user's words in `language`, each once: for marking saved words in a text."""
    return await repository.get_word_names(db, user_id, language)


async def get_vocabulary_page(
    db: AsyncSession,
    user_id: int,
    *,
    language: str,
    query: str | None,
    page: int,
    sort_by: VocabularySortBy,
    sort_order: SortOrder | None = None,
) -> VocabularyPage:
    """Return one page of the user's saved words in `language`.

    `page` is 1-based and pages hold `VOCABULARY_PAGE_SIZE` words. `query` is
    an optional search text; how it is matched is decided by
    `repository.get_vocabulary`. `total` counts every matching word across all
    pages, and `total_pages` is 0 when nothing matches.

    `sort_order` defaults to ascending for `name` and descending (newest
    first) for `created_at`.
    """
    items, total = await repository.get_vocabulary(
        db,
        user_id,
        language=language,
        query=query,
        page=page,
        page_size=VOCABULARY_PAGE_SIZE,
        sort_by=sort_by,
        sort_order=sort_order,
    )
    return VocabularyPage(
        items=[WordOut.model_validate(w) for w in items],
        page=page,
        page_size=VOCABULARY_PAGE_SIZE,
        total=total,
        total_pages=ceil(total / VOCABULARY_PAGE_SIZE) if total else 0,
    )


async def get_word_ids(
    db: AsyncSession,
    user_id: int,
    language: str,
    *,
    requires_audio: bool = False,
    requires_image: bool = False,
    requires_gender: bool = False,
) -> list[int]:
    """Return the ids of the user's saved words in `language`, in no particular order.

    Each `requires_*` flag, when True, restricts the result to words that have
    that field filled in: an audio URL, an image URL, or a grammatical gender.
    Flags that are False do not exclude anything.
    """
    return await repository.get_word_ids(
        db,
        user_id,
        language,
        requires_audio=requires_audio,
        requires_image=requires_image,
        requires_gender=requires_gender,
    )


@dataclass(frozen=True)
class WordSummary:
    """The fields of a saved word needed to compare it with others, nothing more."""

    id: int
    name: str
    stems: list[str]
    defs: list[str]


async def get_word_summaries(db: AsyncSession, user_id: int, word_ids: list[int]) -> list[WordSummary]:
    """Summaries of the user's saved words with these ids, in no particular order.

    Much lighter than `get_words_by_ids`: four columns and no examples, for
    when many words are compared and few are shown. Ids that do not exist or
    belong to another user are skipped.
    """
    rows = await repository.get_word_summary_rows(db, user_id, word_ids)
    return [WordSummary(*row) for row in rows]


async def get_words_by_ids(db: AsyncSession, user_id: int, word_ids: list[int]) -> list[Word]:
    """Load the user's saved words with these ids, in no particular order.

    Ids that do not exist or belong to another user are skipped.
    """
    return await repository.get_words_by_ids(db, user_id, word_ids)


# --------------------------------------------------------------------------- #
# Internals
# --------------------------------------------------------------------------- #


async def get_word(db: AsyncSession, user_id: int, word_id: int) -> Word:
    """One of the user's saved words, with its examples, for other modules (e.g. images).

    Raises:
        WordNotFoundError: no such word, or it belongs to another user.
    """
    return await _get_owned_word(db, user_id, word_id)


async def _get_owned_word(db: AsyncSession, user_id: int, word_id: int) -> Word:
    """Load a saved word together with its examples.

    Raises:
        WordNotFoundError: no such word, or it belongs to another user.
    """
    word = await repository.get_word(db, user_id, word_id)
    if word is None:
        raise WordNotFoundError("Word not found")
    return word


def _to_examples(items) -> list[Example]:
    """Build new `Example` rows from schema objects with `text` and `translation`."""
    return [Example(text=e.text, translation=e.translation) for e in items]


def _comparable(text: str) -> str:
    """`text` as a user would read it: "Año", "año" and "an" + combining tilde + "o" are equal."""
    return unicodedata.normalize("NFC", text).strip().casefold()
