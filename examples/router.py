"""HTTP interface for AI example sentences, and their translation.

Handlers only translate between HTTP and `examples.service`. Every route
answers 404 where example generation is off (`settings.example_generators`
empty), before anything else is checked; the translation route also where
`settings.example_translation` is off.
"""

from contextlib import contextmanager

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from auth.dependencies import get_current_user
from core.database import get_db
from examples import service
from examples.failures import AIError
from examples.http_errors import STATUS_FOR_AI_ERROR
from examples.schemas import ExampleLimitsOut, ExampleOut, ExampleRequest, TranslationOut, TranslationRequest
from settings import settings


def require_example_generation():
    if not settings.example_generators:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not Found")


def require_translation():
    if not settings.example_translation:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not Found")


router = APIRouter(prefix="/examples", tags=["examples"], dependencies=[Depends(require_example_generation)])

_STATUS_FOR_ERROR: dict[type[service.ExamplesError], int] = {
    service.TooManyRequestsError: status.HTTP_429_TOO_MANY_REQUESTS,
    service.ExampleLimitReachedError: status.HTTP_429_TOO_MANY_REQUESTS,
    service.DailyExampleLimitReachedError: status.HTTP_429_TOO_MANY_REQUESTS,
    service.ExampleNotWrittenError: status.HTTP_422_UNPROCESSABLE_CONTENT,
    service.GeneratorBusyError: status.HTTP_503_SERVICE_UNAVAILABLE,
    service.GeneratorTimeoutError: status.HTTP_504_GATEWAY_TIMEOUT,
    service.GeneratorFailedError: status.HTTP_502_BAD_GATEWAY,
}


@contextmanager
def _http_errors():
    """Turn an `ExamplesError` or an `AIError` into an `HTTPException`; an unmapped one becomes a 500.

    The per-minute and daily limits say in `Retry-After` how long to wait.
    """
    try:
        yield
    except service.ExamplesError as exc:
        retry_after = getattr(exc, "retry_after", None)
        raise HTTPException(
            status_code=_STATUS_FOR_ERROR.get(type(exc), status.HTTP_500_INTERNAL_SERVER_ERROR),
            detail=str(exc),
            headers={"Retry-After": str(retry_after)} if retry_after is not None else None,
        ) from exc
    except AIError as exc:
        raise HTTPException(
            status_code=STATUS_FOR_AI_ERROR.get(type(exc), status.HTTP_500_INTERNAL_SERVER_ERROR), detail=str(exc)
        ) from exc


@router.post("/generate", response_model=ExampleOut)
async def generate_example(
    payload: ExampleRequest,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """One AI example sentence for a sense of a word, with an English translation for es and ko.

    A POST, since each one uses up an example where they're limited. Every
    click gives another sentence, different from `existing_examples`.

    422 if the AI answered without a usable example (still counted); 503 if
    it's busy, 504 if it timed out, 502 if it failed (these aren't counted).
    Where examples are limited: 429 when the user has none left in this
    language, or (with `Retry-After`) after too many in a minute or when
    today's are used up for everyone.
    """
    with _http_errors():
        example = await service.generate(
            db,
            current_user.id,
            name=payload.name,
            language=payload.language,
            fl=payload.fl,
            definition=payload.definition,
            stems=payload.stems,
            existing_examples=payload.existing_examples,
        )
    return ExampleOut(text=example.text, translation=example.translation, examples_left=example.examples_left)


@router.post("/translate", response_model=TranslationOut, dependencies=[Depends(require_translation)])
async def translate_example(payload: TranslationRequest, current_user=Depends(get_current_user)):
    """The English translation of an example of a word in Spanish or Korean, by AI. Nothing is saved.

    A body rather than a word id: the word form may not be saved yet. All the
    word's definitions tell the AI which sense the example uses. `rejected`,
    the last translation the user got for this example, asks for a different one.

    422 for English, or if the AI answered without a usable translation; 503
    if it's busy, 504 if it timed out, 502 if it failed. Not limited: example
    translation is for private deployments only.
    """
    with _http_errors():
        translation = await service.translate(
            name=payload.name,
            language=payload.language,
            fl=payload.fl,
            definitions=payload.definitions,
            text=payload.text,
            rejected=payload.rejected,
        )
    return TranslationOut(translation=translation)


@router.get("/limits", response_model=ExampleLimitsOut)
async def get_example_limits(
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """The examples the user has left in each language; all None where examples aren't limited."""
    limits = await service.get_limits(db, current_user.id)
    return ExampleLimitsOut(limit=limits.limit, examples_left=limits.examples_left)
