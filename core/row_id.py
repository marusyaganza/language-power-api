"""Ids of database rows, as a client sends them in a URL.

The tables' ids are PostgreSQL `integer`s. A larger number can't be one, and
comparing a column with it fails ("integer out of range"), so a route that
takes an id refuses it first: a 422 instead of a 500.
"""

from typing import Annotated

from fastapi import Path, Query

MAX_ROW_ID = 2**31 - 1

# For a route's id parameters: /words/{word_id}, ?word_id=...
RowIdPath = Annotated[int, Path(ge=1, le=MAX_ROW_ID)]
RowIdQuery = Annotated[int, Query(ge=1, le=MAX_ROW_ID)]
