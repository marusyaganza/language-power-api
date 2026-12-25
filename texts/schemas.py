from datetime import datetime
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints, field_validator

from core.enabled_language import EnabledLanguage
from core.request_model import RequestModel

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
