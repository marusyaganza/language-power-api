"""AI example sentences for a word: the rules between the route and the generators.

Domain errors only; `examples.router` turns them into HTTP statuses.

Each request goes through, in order: the per-minute limit (in memory, per
account, against repeated clicks), the counts (per account, then per day for
everyone, `words.service.count_use`), and the generator. A request the
provider didn't answer is given back; one it answered without a usable
example stays counted, since its allowance was spent.
"""

import logging
import math
from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from auth.rate_limit import AttemptLimiter
from core.count_kind import CountKind
from core.language import Language
from examples.base import (
    ExampleGenerator,
    ExampleGeneratorBusyError,
    ExampleGeneratorError,
    ExampleGeneratorTimeoutError,
    ExampleRefusedError,
)
from examples.failures import ai_errors
from examples.generators import EXAMPLE_GENERATORS
from examples.prompt import LANGUAGE_NAMES
from settings import settings
from words import service as words_service

logger = logging.getLogger(__name__)

MINUTE = 60


class ExamplesError(Exception):
    """Base of the errors below. The message is safe to show."""


class TooManyRequestsError(ExamplesError):
    """The user asked for too many examples in the last minute. `retry_after`: whole seconds to wait."""

    def __init__(self, retry_after: int):
        super().__init__("Too many examples at once, try again in a moment")
        self.retry_after = retry_after


class ExampleLimitReachedError(ExamplesError):
    """The user has asked for all the examples their account allows in this language."""


class DailyExampleLimitReachedError(ExamplesError):
    """Everyone together has asked for all of today's examples in this language. `retry_after` as above."""

    def __init__(self, retry_after: int):
        super().__init__("The demo's examples for today are used up, try again tomorrow")
        self.retry_after = retry_after


class ExampleNotWrittenError(ExamplesError):
    """The AI answered, but not with a usable example."""


class GeneratorBusyError(ExamplesError):
    """The AI is refusing requests for now, or its free allowance for the day is used up."""


class GeneratorTimeoutError(ExamplesError):
    """The AI didn't answer in time."""


class GeneratorFailedError(ExamplesError):
    """The AI failed or is unreachable."""


@dataclass(frozen=True)
class Example:
    text: str
    translation: str | None  # English; None for English sentences
    examples_left: int | None  # in this language, for this account; None without a limit


@dataclass(frozen=True)
class ExampleLimits:
    limit: int | None  # per language, per account; None: no limit
    examples_left: dict[Language, int | None]


# Per account, by limit: a changed limit gets a fresh count (only tests change it).
_minute_limiters: dict[int, AttemptLimiter] = {}


def generator() -> ExampleGenerator:
    """The generator the route uses: the first engine the deployment offers."""
    return EXAMPLE_GENERATORS[settings.example_generators[0]]


async def generate(
    db: AsyncSession,
    user_id: int,
    *,
    name: str,
    language: Language,
    fl: str,
    definition: str,
    stems: Sequence[str],
    existing_examples: Sequence[str],
) -> Example:
    """One example sentence for `name` in the sense of `definition`, counted against the limits.

    Raises:
        TooManyRequestsError, ExampleLimitReachedError, DailyExampleLimitReachedError:
            a limit refused it, and nothing was counted or sent.
        ExampleNotWrittenError: the AI answered without a usable example (still counted).
        GeneratorBusyError, GeneratorTimeoutError, GeneratorFailedError: the AI
            didn't answer (given back).
    """
    _check_per_minute(user_id)
    per_account = settings.examples_per_language
    try:
        counted = await words_service.count_use(
            db,
            user_id,
            CountKind.EXAMPLE,
            language,
            per_account=per_account,
            per_day=settings.daily_examples_per_language,
        )
    except words_service.CountLimitReachedError as exc:
        raise ExampleLimitReachedError(
            f"You've used your {per_account} {LANGUAGE_NAMES[language]} examples in this demo"
        ) from exc
    except words_service.DailyCountLimitReachedError as exc:
        raise DailyExampleLimitReachedError(retry_after=exc.retry_after) from exc

    try:
        example = await generator().generate(name, language, fl, definition, stems, existing_examples)
    except ExampleRefusedError as exc:
        logger.warning("No usable example for language=%s: %s", language, exc)
        raise ExampleNotWrittenError("Couldn't generate an example, try again or write your own") from exc
    except ExampleGeneratorError as exc:
        # Messages never hold the request or the credentials (examples.base).
        logger.warning("Example generation failed for language=%s: %s", language, exc)
        if counted:
            await words_service.give_back_use(db, user_id, counted)
        if isinstance(exc, ExampleGeneratorBusyError):
            raise GeneratorBusyError("The AI is busy, try again later") from exc
        if isinstance(exc, ExampleGeneratorTimeoutError):
            raise GeneratorTimeoutError("The AI didn't answer in time, try again") from exc
        raise GeneratorFailedError("The AI isn't available right now, try again later") from exc
    return Example(text=example.text, translation=example.translation, examples_left=counted.left if counted else None)


async def translate(
    *, name: str, language: Language, fl: str, definitions: Sequence[str], text: str, rejected: str | None
) -> str:
    """The English translation of an example of `name`, by the AI. Not limited: private deployments only.

    Raises:
        AINoAnswerError: the AI answered without a usable translation.
        AIBusyError, AITimeoutError, AIFailedError: the AI didn't answer.
    """
    with ai_errors(f"Translation for language={language}", "Couldn't translate this example"):
        return await generator().translate(name, language, fl, definitions, text, rejected)


async def get_limits(db: AsyncSession, user_id: int) -> ExampleLimits:
    """The per-account limit, and how many examples the user has left in each language offered."""
    limit = settings.examples_per_language
    return ExampleLimits(
        limit=limit, examples_left=await words_service.uses_left(db, user_id, CountKind.EXAMPLE, limit)
    )


def _check_per_minute(user_id: int) -> None:
    limit = settings.example_requests_per_minute
    if limit is None:
        return
    limiter = _minute_limiters.get(limit)
    if limiter is None:
        limiter = _minute_limiters[limit] = AttemptLimiter(limit, MINUTE)
    wait = limiter.acquire(str(user_id))
    if wait is not None:
        raise TooManyRequestsError(retry_after=math.ceil(wait))
