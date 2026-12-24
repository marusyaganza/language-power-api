from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints

from core.enabled_language import EnabledLanguage
from core.language import Language
from words.schemas import (
    MAX_DEFINITION_LENGTH,
    MAX_EXAMPLE_LENGTH,
    MAX_EXAMPLES,
    MAX_FL_LENGTH,
    MAX_NAME_LENGTH,
    MAX_STEMS,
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
