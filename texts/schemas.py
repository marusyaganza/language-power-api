import unicodedata
from datetime import datetime
from typing import Annotated, Self

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator

from core.enabled_language import EnabledLanguage
from core.request_model import RequestModel
from examples import word_form_prompt
from words.schemas import MAX_EXAMPLE_LENGTH, MAX_NAME_LENGTH

# In characters, like Python's len() and PostgreSQL's char_length(). A pasted
# .srt file of a 54-minute episode, timestamps included, is about 51,500.
MAX_BODY_LENGTH = 100_000
MAX_TITLE_LENGTH = 200
# The list's stand-in for a missing title.
PREVIEW_LENGTH = 60


def _not_blank(value: str) -> str:
    if not value.strip():
        raise ValueError("The text is empty")
    return value


def _blank_to_none(value: str) -> str | None:
    return value or None


# Stored as sent, spaces and line breaks included: only checked.
Body = Annotated[str, Field(max_length=MAX_BODY_LENGTH), AfterValidator(_not_blank)]
# Trimmed; a blank one is no title.
Title = Annotated[
    str, StringConstraints(strip_whitespace=True, max_length=MAX_TITLE_LENGTH), AfterValidator(_blank_to_none)
]


class TextCreate(RequestModel):
    title: Title | None = None
    language: EnabledLanguage
    body: Body


class TextUpdate(RequestModel):
    """Fields left out are unchanged. A null title removes it; the body can't be null."""

    title: Title | None = None
    body: Body | None = None

    @field_validator("body")
    @classmethod
    def body_not_null(cls, value: str | None) -> str:
        # Runs only for a body that was sent: one left out stays None, unchanged.
        if value is None:
            raise ValueError("The text can't be null")
        return value


class TextOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str | None
    language: str
    body: str
    created_at: datetime
    updated_at: datetime


class TextSummary(BaseModel):
    """A text in the list, without its body."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str | None
    preview: str  # the body's first PREVIEW_LENGTH characters
    language: str
    length: int  # the body's length in characters
    created_at: datetime
    updated_at: datetime


def _collapse_spaces(value: str) -> str:
    return " ".join(value.split())


def _made_of_words(value: str) -> str:
    """Letters and the spaces or punctuation between them, as selected in a text: no symbols or controls."""
    if not any(char.isalpha() for char in value):
        raise ValueError("The selection has no words")
    for char in value:
        if not (char.isspace() or unicodedata.category(char)[0] in "LMNP"):
            raise ValueError("The selection must be words from the text")
    return value


# Spaces collapsed first, so a line break in the selection counts as one space.
Selection = Annotated[
    str,
    AfterValidator(_collapse_spaces),
    StringConstraints(min_length=1, max_length=MAX_NAME_LENGTH),
    AfterValidator(_made_of_words),
]
Sentence = Annotated[
    str, AfterValidator(_collapse_spaces), StringConstraints(min_length=1, max_length=MAX_EXAMPLE_LENGTH)
]


class WordFormRequest(RequestModel):
    """A word or phrase selected in a text, with the sentence it's in (as the app's example would be)."""

    language: EnabledLanguage
    selection: Selection  # at most a word form's name
    sentence: Sentence  # at most an example
    # The AI's last definition for this selection, which the user says is wrong.
    rejected_definition: (
        Annotated[str, StringConstraints(strip_whitespace=True, max_length=word_form_prompt.MAX_DEFINITION_LENGTH)]
        | None
    ) = None

    @model_validator(mode="after")
    def selection_in_sentence(self) -> Self:
        # Both have their spaces collapsed; case aside, the selection is a part of its sentence.
        if self.selection.casefold() not in self.sentence.casefold():
            raise ValueError("The selection must be in its sentence")
        return self


class WordFormOut(BaseModel):
    """The word form's values, to check before saving: nothing is saved."""

    name: str
    fl: str  # one of the form's part-of-speech choices for the language
    definition: str  # English: the meaning in this sentence
    translation: str | None  # the sentence in English; None for English, or when the AI's wasn't usable
