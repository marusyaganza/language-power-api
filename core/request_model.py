"""Request bodies whose text PostgreSQL can store.

PostgreSQL text can't hold the NUL character (U+0000): a query or INSERT with
one fails with a DataError, a 500. JSON allows it ("\\u0000"), and a pasted
text can have one (a UTF-16 file read as UTF-8 is full of them). It's
invisible and means nothing in a text, so requests drop it before anything
else is checked: limits count what's stored, and a text of only NULs is empty.
"""

from typing import Annotated, Any

from pydantic import BaseModel, BeforeValidator, field_validator

NUL = "\x00"


def remove_nul(value: Any) -> Any:
    """`value` with NUL characters removed from a string, or from each string in a list; anything else unchanged."""
    if isinstance(value, str):
        return value.replace(NUL, "")
    if isinstance(value, list):
        return [remove_nul(item) for item in value]
    return value


class RequestModel(BaseModel):
    """A request body: `remove_nul` runs on every field as sent, before its own validation.

    A nested model is cleaned by its own class, so it should be a `RequestModel` too.
    """

    @field_validator("*", mode="before")
    @classmethod
    def _without_nul(cls, value: Any) -> Any:
        return remove_nul(value)


# For a query parameter that reaches PostgreSQL.
NoNulStr = Annotated[str, BeforeValidator(remove_nul)]
