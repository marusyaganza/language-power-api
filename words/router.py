"""HTTP interface for the words module.

Handlers only translate between HTTP and `words.service`: they read the
request, pass in the acting user, and map service errors to status codes.
What each operation actually does is documented on the service functions.
"""

from contextlib import contextmanager

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from auth.dependencies import get_current_user
from core.database import get_db
from core.enabled_language import EnabledLanguage
from core.request_model import NoNulStr
from core.row_id import RowIdPath
from words import service
from words.schemas import (
    MAX_QUERY_LENGTH,
    SearchLimits,
    SortOrder,
    VocabularyPage,
    VocabularySortBy,
    WordCreate,
    WordOut,
    WordSearchRequest,
    WordSearchResponse,
    WordUpdate,
)

router = APIRouter(prefix="/words", tags=["words"])

_STATUS_FOR_ERROR: dict[type[service.WordsError], int] = {
    service.UnsupportedLanguageError: status.HTTP_400_BAD_REQUEST,
    service.DefinitionNotFoundError: status.HTTP_404_NOT_FOUND,
    service.DictionaryUnavailableError: status.HTTP_503_SERVICE_UNAVAILABLE,
    service.WordNotFoundError: status.HTTP_404_NOT_FOUND,
    service.WordAlreadySavedError: status.HTTP_409_CONFLICT,
    service.SearchLimitReachedError: status.HTTP_429_TOO_MANY_REQUESTS,
    service.DailySearchLimitReachedError: status.HTTP_429_TOO_MANY_REQUESTS,
    service.WordLimitReachedError: status.HTTP_409_CONFLICT,
    service.AudioGenerationOffError: status.HTTP_422_UNPROCESSABLE_CONTENT,
    service.GeneratedAudioExpiredError: status.HTTP_409_CONFLICT,
    service.GeneratedAudioMismatchError: status.HTTP_422_UNPROCESSABLE_CONTENT,
    service.MediaStorageUnavailableError: status.HTTP_503_SERVICE_UNAVAILABLE,
    service.ImageSearchOffError: status.HTTP_422_UNPROCESSABLE_CONTENT,
    service.PickedImageGoneError: status.HTTP_409_CONFLICT,
    service.PickedImageUnavailableError: status.HTTP_503_SERVICE_UNAVAILABLE,
}


@contextmanager
def _http_errors():
    """Turn a `WordsError` raised inside the block into an `HTTPException`.

    An error missing from `_STATUS_FOR_ERROR` becomes a 500, so a new error
    type added to the service is never silently reported as a client error.
    When today's searches are used up, a `Retry-After` header says how long
    until they start again.
    """
    try:
        yield
    except service.WordsError as exc:
        headers = None
        if isinstance(exc, service.DailySearchLimitReachedError):
            headers = {"Retry-After": str(exc.retry_after)}
        raise HTTPException(
            status_code=_STATUS_FOR_ERROR.get(type(exc), status.HTTP_500_INTERNAL_SERVER_ERROR),
            detail=str(exc),
            headers=headers,
        ) from exc


@router.post("/search", response_model=WordSearchResponse)
async def search_words(
    payload: WordSearchRequest,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """Search the dictionary, flagging words the user has already saved.

    A POST although it mostly reads: where searches are limited, each one
    uses one up. Browsers don't send the `SameSite=Lax` session cookie with a
    cross-site POST, as they do with a link to a GET, so another site can't
    spend a user's searches.

    404 if the dictionary has no entry,
    503 if the dictionary itself failed (worth retrying later; the search
    isn't counted).
    Spelling suggestions are a normal 200 response. Where searches are
    limited: 429 when the user has none left in this language, or (with
    `Retry-After`) when today's searches are used up for everyone.
    """
    with _http_errors():
        return await service.search_words(db, current_user.id, query=payload.query, language=payload.language)


@router.get("/search-limits", response_model=SearchLimits)
async def get_search_limits(
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """The searches the user has left in each language; all None where searches aren't limited."""
    return await service.get_search_limits(db, current_user.id)


@router.post("/save", response_model=WordOut, status_code=status.HTTP_201_CREATED)
async def create_word(
    payload: WordCreate,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """Save a word to the user's vocabulary.

    409 if it is already saved, or the account has all the words it may have.
    """
    with _http_errors():
        return await service.save_word(db, current_user.id, payload)


@router.get("/vocabulary", response_model=VocabularyPage)
async def list_vocabulary(
    language: EnabledLanguage,
    query: NoNulStr | None = Query(default=None, max_length=MAX_QUERY_LENGTH),
    page: int = Query(default=1, ge=1),
    sort_by: VocabularySortBy = Query(default=VocabularySortBy.created_at),
    sort_order: SortOrder | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """Return one page of the user's saved words in a language.

    Without `sort_order`, names sort A–Z and dates newest first.
    """
    with _http_errors():
        return await service.get_vocabulary_page(
            db,
            current_user.id,
            language=language,
            query=query,
            page=page,
            sort_by=sort_by,
            sort_order=sort_order,
        )


@router.get("/names", response_model=list[str])
async def list_word_names(
    language: EnabledLanguage,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """The names of the user's saved words in a language, each once, sorted.

    For marking the words of a text that are already saved.
    """
    return await service.get_word_names(db, current_user.id, language)


@router.patch("/{word_id}", response_model=WordOut)
async def edit_word(
    word_id: RowIdPath,
    payload: WordUpdate,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """Edit a saved word. Fields left out of the body are unchanged. 404 if not found, 422 for an impossible id.

    With `audio_token` (from POST /audio/generate), that audio becomes the
    word's own: 409 if it expired (generate it again), 422 if it was made for
    another word, 503 if it couldn't be stored (save again).

    With `img_pick` (an image from GET /images/search), the server downloads
    that image and stores a 512 px copy as the word's own: 409 if the source
    no longer has it (pick another), 422 where image search is off, 503 if it
    couldn't be fetched or stored (save again). With `img_pick` source "used"
    (from GET /images/suggestions' `used_before`), the image of that word of
    yours is reused: 409 if it's gone (pick another).
    """
    with _http_errors():
        return await service.update_word(db, current_user.id, word_id, payload)


@router.delete("/{word_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_word(
    word_id: RowIdPath,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """Delete a saved word. 404 if the user has no such word, 422 for an impossible id."""
    with _http_errors():
        await service.delete_word(db, current_user.id, word_id)
