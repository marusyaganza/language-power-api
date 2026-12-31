from abc import ABC, abstractmethod
from collections.abc import Sequence
from dataclasses import dataclass

from core.example_engine import ExampleEngine
from core.language import Language
from examples import translation_prompt, word_form_prompt
from examples.answers import json_object
from examples.prompt import MAX_EXISTING_EXAMPLES, ExampleRequest, cut, messages, read_answer
from examples.translation_prompt import TranslationRequest
from examples.word_form_prompt import GeneratedWordForm, WordFormRequest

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
    """The provider answered, but not with a usable answer: a refusal, junk, or a sentence without the word."""


class ExampleGenerator(ABC):
    """One AI provider that writes example sentences, fills word forms from texts and translates examples.

    Each provider has its own class, like each image search API. The rest of
    the app only calls `generate`, `word_form` and `translate`.

    Each builds its prompt (`examples.prompt`, `examples.word_form_prompt`,
    `examples.translation_prompt`),
    calls `_complete`, the only part that talks to the provider, through
    `_ask` (once more after a timeout), and checks the answer.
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
        content = await self._ask(messages(request))
        answer = read_answer(content, request, stems)
        if answer is None:
            raise ExampleRefusedError("The provider didn't write a usable example")
        text, translation = answer
        return GeneratedExample(text=text, translation=translation)

    async def word_form(
        self, language: Language, selection: str, sentence: str, rejected_definition: str | None = None
    ) -> GeneratedWordForm:
        """A word form's values for a phrase or word selected in a text: its meaning in `sentence`.

        `rejected_definition` is the AI's last definition for it, which the user
        said is wrong: the new one should differ.

        Raises:
            ExampleRefusedError: no usable name and definition in the answer.
            ExampleGeneratorTimeoutError: no answer in time, twice.
            ExampleGeneratorBusyError, ExampleGeneratorError: the provider failed.
        """
        request = WordFormRequest(language, selection, sentence, rejected_definition)
        data = await self._ask_json(
            word_form_prompt.messages(request),
            max_tokens=word_form_prompt.MAX_TOKENS,
            temperature=word_form_prompt.TEMPERATURE,
        )
        form = word_form_prompt.read_word_form(data, request)
        if form is None:
            raise ExampleRefusedError("The provider didn't fill the word form")
        return form

    async def translate(
        self,
        name: str,
        language: Language,
        fl: str,
        definitions: Sequence[str],
        text: str,
        rejected: str | None = None,
    ) -> str:
        """The English translation of `text`, an example of the word `name` (Spanish or Korean).

        The word's definitions tell the model which sense the example uses.
        `rejected` is the last translation the user got for this example: the
        new one should differ.

        Raises:
            ExampleRefusedError: no usable translation in the answer.
            ExampleGeneratorTimeoutError: no answer in time, twice.
            ExampleGeneratorBusyError, ExampleGeneratorError: the provider failed.
        """
        request = TranslationRequest(name, language, fl, definitions, text, rejected)
        data = await self._ask_json(
            translation_prompt.messages(request),
            max_tokens=translation_prompt.MAX_TOKENS,
            temperature=translation_prompt.TEMPERATURE,
        )
        translation = translation_prompt.read_translation(data)
        if translation is None:
            raise ExampleRefusedError("The provider didn't translate the example")
        return translation

    async def _ask(self, messages: list[dict], **options: float) -> str:
        """`_complete`, sent once more after a timeout."""
        for _ in range(ATTEMPTS - 1):
            try:
                return await self._complete(messages, **options)
            except ExampleGeneratorTimeoutError:
                pass
        return await self._complete(messages, **options)

    async def _ask_json(self, messages: list[dict], **options: float) -> dict:
        """The JSON object in the model's answer to a fixed system message and a user message.

        For every AI feature with a JSON answer; each checks the object itself.

        Raises:
            ExampleRefusedError: the answer has no JSON object, or was cut off or empty.
            ExampleGeneratorTimeoutError, ExampleGeneratorBusyError, ExampleGeneratorError.
        """
        data = json_object(await self._ask(messages, **options))
        if data is None:
            raise ExampleRefusedError("The provider's answer has no JSON object")
        return data

    @abstractmethod
    async def _complete(
        self, messages: list[dict], *, max_tokens: int | None = None, temperature: float | None = None
    ) -> str:
        """The model's answer to these chat messages, as text.

        `max_tokens` and `temperature` default to the provider's settings for example sentences.

        Raises:
            ExampleRefusedError: the answer was cut off or empty.
            ExampleGeneratorTimeoutError, ExampleGeneratorBusyError, ExampleGeneratorError.
        """
