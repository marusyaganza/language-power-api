"""The errors every AI route raises when the AI can't help, whatever the feature.

Services wrap their generator calls in `ai_errors`; routers map these errors
with `examples.http_errors.STATUS_FOR_AI_ERROR`, so every AI route answers a
failure the same way and never with a 500. Example generation keeps its own
errors, because it gives a counted request back between catching and raising.
"""

import logging
from collections.abc import Iterator
from contextlib import contextmanager

from examples.base import (
    ExampleGeneratorBusyError,
    ExampleGeneratorError,
    ExampleGeneratorTimeoutError,
    ExampleRefusedError,
)

logger = logging.getLogger(__name__)


class AIError(Exception):
    """Base of the errors below. The message is safe to show."""


class AINoAnswerError(AIError):
    """The AI answered, but not with anything usable."""


class AIBusyError(AIError):
    """The AI is refusing requests for now, or its free allowance for the day is used up."""


class AITimeoutError(AIError):
    """The AI didn't answer in time."""


class AIFailedError(AIError):
    """The AI failed or is unreachable."""


@contextmanager
def ai_errors(feature: str, no_answer: str) -> Iterator[None]:
    """Turn a generator's errors into `AIError`s, logging them under `feature`.

    `no_answer` is the message for an answer that wasn't usable. Generator
    messages never hold the request or the credentials (`examples.base`), so
    they're safe to log.
    """
    try:
        yield
    except ExampleRefusedError as exc:
        logger.warning("%s: no usable answer: %s", feature, exc)
        raise AINoAnswerError(no_answer) from exc
    except ExampleGeneratorBusyError as exc:
        logger.warning("%s failed: %s", feature, exc)
        raise AIBusyError("The AI is busy, try again later") from exc
    except ExampleGeneratorTimeoutError as exc:
        logger.warning("%s failed: %s", feature, exc)
        raise AITimeoutError("The AI didn't answer in time, try again") from exc
    except ExampleGeneratorError as exc:
        logger.warning("%s failed: %s", feature, exc)
        raise AIFailedError("The AI isn't available right now, try again later") from exc
