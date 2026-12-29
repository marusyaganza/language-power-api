"""HTTP interface for texts.

Handlers only translate between HTTP and `texts.service`. Every route answers
404 where texts are off (`settings.texts_enabled`), before anything else is
checked.
"""

from contextlib import contextmanager

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from auth.dependencies import get_current_user
from core.database import get_db
from core.enabled_language import EnabledLanguage
from core.row_id import RowIdPath
from examples.failures import AIError
from examples.http_errors import STATUS_FOR_AI_ERROR
from settings import settings
from texts import service
from texts.schemas import TextCreate, TextOut, TextSummary, TextUpdate, WordFormOut, WordFormRequest


def require_texts():
    if not settings.texts_enabled:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not Found")


def require_ai():
    """AI routes need an AI engine too (`settings.example_generators`): the config's `texts_ai`."""
    if not settings.example_generators:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not Found")


router = APIRouter(prefix="/texts", tags=["texts"], dependencies=[Depends(require_texts)])

_STATUS_FOR_ERROR: dict[type[service.TextsError], int] = {
    service.TextNotFoundError: status.HTTP_404_NOT_FOUND,
}


@contextmanager
def _http_errors():
    """Turn a `TextsError` or an `AIError` into an `HTTPException`; an unmapped one becomes a 500."""
    try:
        yield
    except service.TextsError as exc:
        raise HTTPException(
            status_code=_STATUS_FOR_ERROR.get(type(exc), status.HTTP_500_INTERNAL_SERVER_ERROR), detail=str(exc)
        ) from exc
    except AIError as exc:
        raise HTTPException(
            status_code=STATUS_FOR_AI_ERROR.get(type(exc), status.HTTP_500_INTERNAL_SERVER_ERROR), detail=str(exc)
        ) from exc


@router.get("", response_model=list[TextSummary])
async def list_texts(
    language: EnabledLanguage | None = None,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """The user's texts, newest first, in `language` or in every language.

    Without bodies: `preview` is the body's first 60 characters, for a text
    without a title, and `length` its length in characters.
    """
    return await service.list_texts(db, current_user.id, language=language)


@router.post("", response_model=TextOut, status_code=status.HTTP_201_CREATED)
async def create_text(
    payload: TextCreate,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """Save a text in a language. 422 for an empty body, one over 100,000 characters, or a title over 200."""
    return await service.create_text(db, current_user.id, payload)


@router.post("/word-form", response_model=WordFormOut, dependencies=[Depends(require_ai)])
async def fill_word_form(payload: WordFormRequest, current_user=Depends(get_current_user)):
    """The word form's values for a word or phrase selected in a text: its dictionary form, part of
    speech, meaning in `sentence`, and for es and ko the sentence's English translation.

    Filled by the AI, to check before saving with `POST /words/save`; nothing is
    saved. `rejected_definition`, the AI's last definition, asks for another
    meaning. 422 for a selection over 100 characters, not made of words, or not
    in its sentence, or a sentence over 500; 422 too if the AI answered without
    a usable form; 503 if it's busy, 504 if it timed out, 502 if it failed. 404
    where texts or AI are off.
    """
    with _http_errors():
        return await service.fill_word_form(
            payload.language, payload.selection, payload.sentence, payload.rejected_definition
        )


@router.get("/{text_id}", response_model=TextOut)
async def get_text(
    text_id: RowIdPath,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """One of the user's texts, with its body. 404 if the user has no such text."""
    with _http_errors():
        return await service.get_text(db, current_user.id, text_id)


@router.patch("/{text_id}", response_model=TextOut)
async def edit_text(
    text_id: RowIdPath,
    payload: TextUpdate,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """Change a text's title or body; fields left out are unchanged, and a null title removes it. 404 if not found."""
    with _http_errors():
        return await service.update_text(db, current_user.id, text_id, payload)


@router.delete("/{text_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_text(
    text_id: RowIdPath,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """Delete a text; words saved from it stay. 404 if the user has no such text."""
    with _http_errors():
        await service.delete_text(db, current_user.id, text_id)
