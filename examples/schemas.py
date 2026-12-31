from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints, field_validator

from core.enabled_language import EnabledLanguage
from core.language import Language
from core.request_model import RequestModel
from words.schemas import (
    MAX_DEFINITION_LENGTH,
    MAX_DEFINITIONS,
    MAX_EXAMPLE_LENGTH,
    MAX_EXAMPLES,
    MAX_FL_LENGTH,
    MAX_NAME_LENGTH,
    MAX_STEMS,
    Definition,
    Stem,
)

ExampleText = Annotated[str, Field(max_length=MAX_EXAMPLE_LENGTH)]


class ExampleRequest(BaseModel):
    """One sense of a word, as the word form has it: the word needn't be saved yet."""

    # Stripped, so a blank one is a 422 rather than a word nothing can be checked against.
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_NAME_LENGTH)]
    language: EnabledLanguage
    fl: str = Field(default="", max_length=MAX_FL_LENGTH)  # part of speech
    definition: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_DEFINITION_LENGTH)]
    # The word's other forms, to recognise it in the sentence.
    stems: list[Stem] = Field(default=[], max_length=MAX_STEMS)
    # The form's examples: the new one should differ (only the last few are sent to the AI).
    existing_examples: list[ExampleText] = Field(default=[], max_length=MAX_EXAMPLES)


class ExampleOut(BaseModel):
    text: str
    translation: str | None  # English; None for English sentences
    examples_left: int | None  # in this language; None: no limit


class ExampleLimitsOut(BaseModel):
    limit: int | None  # examples per language for an account; None: no limit
    examples_left: dict[Language, int | None]


class TranslationRequest(RequestModel):
    """An example of a word, to translate into English, with the word as the form has it (maybe unsaved)."""

    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_NAME_LENGTH)]
    language: EnabledLanguage
    fl: str = Field(default="", max_length=MAX_FL_LENGTH)  # part of speech
    # All of the word's definitions: they tell the AI which sense the example uses (only the first few are sent).
    definitions: list[Definition] = Field(default=[], max_length=MAX_DEFINITIONS)
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_EXAMPLE_LENGTH)]
    # The last translation the user got for this example: the new one should differ.
    rejected: str | None = Field(default=None, max_length=MAX_EXAMPLE_LENGTH)

    @field_validator("language")
    @classmethod
    def not_english(cls, language: Language) -> Language:
        # English examples have no translation field.
        if language == Language.EN:
            raise ValueError("English examples aren't translated")
        return language


class TranslationOut(BaseModel):
    translation: str  # English
