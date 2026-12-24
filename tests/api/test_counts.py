# tests/api/test_counts.py
"""The demo's counts: searches and generated examples are counted apart, in the same tables."""

from datetime import date

import pytest

from core.count_kind import CountKind
from tests.api.conftest import signup
from words import repository

pytestmark = pytest.mark.anyio

DAY = date(2026, 12, 20)


async def test_examples_use_up_their_own_limit_not_the_searches(db, make_client):
    user_id = (await signup(make_client()))["id"]

    assert await repository.add_count(db, user_id, CountKind.EXAMPLE, "es", limit=1) == 1
    assert await repository.add_count(db, user_id, CountKind.EXAMPLE, "es", limit=1) is None
    assert await repository.add_count(db, user_id, CountKind.SEARCH, "es", limit=1) == 1

    assert await repository.get_counts(db, user_id, CountKind.EXAMPLE) == {"es": 1}
    assert await repository.get_counts(db, user_id, CountKind.SEARCH) == {"es": 1}


async def test_giving_back_an_example_leaves_the_searches_alone(db, make_client):
    user_id = (await signup(make_client()))["id"]
    await repository.add_count(db, user_id, CountKind.SEARCH, "en", limit=5)
    await repository.add_count(db, user_id, CountKind.EXAMPLE, "en", limit=5)

    await repository.remove_count(db, user_id, CountKind.EXAMPLE, "en")

    assert await repository.get_counts(db, user_id, CountKind.SEARCH) == {"en": 1}
    assert await repository.get_counts(db, user_id, CountKind.EXAMPLE) == {"en": 0}


async def test_the_daily_counts_are_apart_too(db):
    assert await repository.add_daily_count(db, DAY, CountKind.SEARCH, "ko", limit=1) == 1
    assert await repository.add_daily_count(db, DAY, CountKind.SEARCH, "ko", limit=1) is None
    assert await repository.add_daily_count(db, DAY, CountKind.EXAMPLE, "ko", limit=1) == 1

    await repository.remove_daily_count(db, DAY, CountKind.EXAMPLE, "ko")

    assert await repository.add_daily_count(db, DAY, CountKind.EXAMPLE, "ko", limit=1) == 1
    assert await repository.add_daily_count(db, DAY, CountKind.SEARCH, "ko", limit=1) is None
