from abc import ABC, abstractmethod
from collections.abc import Sequence
from dataclasses import dataclass

from core.example_engine import ExampleEngine
from core.language import Language
from examples.prompt import MAX_EXISTING_EXAMPLES, ExampleRequest, cut, messages, read_answer

# Most answers take 1–2 s, but some never come (findings/example-models in the notes):
# a request that times out is sent once more.
ATTEMPTS = 2


@dataclass(frozen=True)
class GeneratedExample:
    text: str
    translation: str | None  # English; None for English sentences


class ExampleGeneratorError(Exception):
    """The provider could not be reached or failed.

    The message is safe to log and show: it never contains the token or the account id.
    """


class ExampleGeneratorTimeoutError(ExampleGeneratorError):
    """The provider didn't answer in time, twice."""


class ExampleGeneratorBusyError(ExampleGeneratorError):
    """The provider refused the request for now: too many requests, or the day's free allowance is used up."""


class ExampleRefusedError(ExampleGeneratorError):
    """The provider answered, but not with a usable example: a refusal, junk, or a sentence without the word."""


class ExampleGenerator(ABC):
    """One AI provider that writes an example sentence for one sense of a word.

    Each provider has its own class, like each image search API. The rest of
    the app only calls `generate`.

    `generate` builds the prompt (`examples.prompt`), calls `_complete`, the
    only part that talks to the provider (the mock replaces just that), retries
    once after a timeout, and checks the answer.
    """

    engine: ExampleEngine

    async def generate(
        self,
        name: str,
        language: Language,
        fl: str,
        definition: str,
        stems: Sequence[str] = (),
        existing_examples: Sequence[str] = (),
    ) -> GeneratedExample:
        """One example sentence that uses `name` in the sense of `definition`.

        `stems` are the word's other forms, to recognise it in the sentence.
        `existing_examples` are sentences the word already has: the new one
        should differ from them (only the last few are sent).

        Raises:
            ExampleRefusedError: no usable example in the answer.
            ExampleGeneratorTimeoutError: no answer in time, twice.
            ExampleGeneratorBusyError, ExampleGeneratorError: the provider failed.
        """
        request = ExampleRequest(
            name=name,
            language=language,
            fl=fl,
            definition=definition,
            existing_examples=[cut(text) for text in existing_examples if text.strip()][-MAX_EXISTING_EXAMPLES:],
        )
        for attempt in range(ATTEMPTS):
            try:
                content = await self._complete(messages(request))
                break
            except ExampleGeneratorTimeoutError:
                if attempt == ATTEMPTS - 1:
                    raise
        answer = read_answer(content, request, stems)
        if answer is None:
            raise ExampleRefusedError("The provider didn't write a usable example")
        text, translation = answer
        return GeneratedExample(text=text, translation=translation)

    @abstractmethod
    async def _complete(self, messages: list[dict]) -> str:
        """The model's answer to these chat messages, as text.

        Raises:
            ExampleRefusedError: the answer was cut off or empty.
            ExampleGeneratorTimeoutError, ExampleGeneratorBusyError, ExampleGeneratorError.
        """
