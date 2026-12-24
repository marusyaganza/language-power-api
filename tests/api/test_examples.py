"""AI example sentences (POST /examples/generate, GET /examples/limits), with the mock Cloudflare."""

import pytest

from core.example_engine import ExampleEngine
from examples.base import ExampleGeneratorBusyError, ExampleGeneratorError, ExampleGeneratorTimeoutError
from examples.generators import EXAMPLE_GENERATORS
from settings import settings
from tests.api.conftest import signup

pytestmark = pytest.mark.anyio

MOCK = EXAMPLE_GENERATORS[ExampleEngine.CLOUDFLARE]


@pytest.fixture
def examples_on(monkeypatch):
    monkeypatch.setattr(settings, "example_generators", [ExampleEngine.CLOUDFLARE])
    monkeypatch.setattr(MOCK, "requests", [])


def entry(**fields):
    return {
        "name": "casa",
        "language": "es",
        "fl": "noun",
        "definition": "house, home",
        "stems": ["casas"],
        "existing_examples": [],
        **fields,
    }


async def generate(client, **fields):
    return await client.post("/examples/generate", json=entry(**fields))


async def examples_left(client, language="es"):
    return (await client.get("/examples/limits")).json()["examples_left"][language]


@pytest.fixture
def failing(monkeypatch):
    """Make the mock fail with an error; returns a function that sets it."""

    def fail_with(error):
        async def request(body):
            raise error

        monkeypatch.setattr(MOCK, "_request", request)

    return fail_with


# --------------------------------------------------------------------------- #
# Off, signed out, bad input
# --------------------------------------------------------------------------- #


async def test_off_by_default_every_route_is_404(client):
    assert (await generate(client)).status_code == 404
    assert (await client.get("/examples/limits")).status_code == 404


async def test_signed_out_is_401(make_client, examples_on):
    assert (await generate(make_client())).status_code == 401


async def test_a_language_the_deployment_doesnt_offer_is_422(client, examples_on, monkeypatch):
    monkeypatch.setattr(settings, "enabled_languages", ["en", "es"])
    assert (await generate(client, name="집", language="ko")).status_code == 422
    assert MOCK.requests == []


@pytest.mark.parametrize("field", ["name", "definition"])
async def test_a_blank_name_or_definition_is_422(client, examples_on, field):
    assert (await generate(client, **{field: "   "})).status_code == 422
    assert MOCK.requests == []


# --------------------------------------------------------------------------- #
# Generating
# --------------------------------------------------------------------------- #


async def test_an_example_with_its_translation(client, examples_on):
    response = await generate(client)

    assert response.status_code == 200, response.text
    assert response.json() == {
        "text": "Este es el ejemplo 1 de casa.",
        "translation": "This is example 1 for casa.",
        "examples_left": None,
    }


async def test_english_has_no_translation(client, examples_on):
    response = await generate(client, name="house", language="en", stems=[])
    assert response.json()["translation"] is None


async def test_existing_examples_reach_the_ai_so_each_click_differs(client, examples_on):
    response = await generate(client, existing_examples=["Mi casa es pequeña.", "  ", "La casa es azul."])

    assert response.json()["text"] == "Este es el ejemplo 3 de casa."  # the blank one isn't sent
    [request] = MOCK.requests
    assert "La casa es azul." in request["messages"][-1]["content"]


async def test_no_usable_example_is_422_and_still_counts(client, examples_on, monkeypatch):
    monkeypatch.setattr(settings, "examples_per_language", 3)

    response = await generate(client, name="unwritable", stems=[])

    assert response.status_code == 422
    assert response.json()["detail"].startswith("Couldn't generate an example")
    assert await examples_left(client) == 2


@pytest.mark.parametrize(
    ("error", "status"),
    [
        (ExampleGeneratorBusyError("Cloudflare is busy"), 503),
        (ExampleGeneratorTimeoutError("Cloudflare timed out"), 504),
        (ExampleGeneratorError("Cloudflare answered with status 401"), 502),
    ],
)
async def test_an_ai_that_doesnt_answer_is_given_back(client, examples_on, failing, monkeypatch, error, status):
    monkeypatch.setattr(settings, "examples_per_language", 3)
    monkeypatch.setattr(settings, "daily_examples_per_language", 1)
    failing(error)

    response = await generate(client)

    assert response.status_code == status
    assert "Cloudflare" not in response.json()["detail"]
    assert await examples_left(client) == 3
    # Today's only example is still there.
    monkeypatch.delattr(MOCK, "_request")  # back to the mock's own
    assert (await generate(client)).status_code == 200


# --------------------------------------------------------------------------- #
# Limits
# --------------------------------------------------------------------------- #


async def test_the_account_limit_counts_down_then_refuses(client, examples_on, monkeypatch):
    monkeypatch.setattr(settings, "examples_per_language", 2)
    assert await examples_left(client) == 2

    assert (await generate(client)).json()["examples_left"] == 1
    assert (await generate(client)).json()["examples_left"] == 0
    refused = await generate(client)

    assert refused.status_code == 429
    assert refused.json()["detail"] == "You've used your 2 Spanish examples in this demo"
    assert len(MOCK.requests) == 2
    # Per language, and apart from the searches.
    assert (await generate(client, name="house", language="en", stems=[])).status_code == 200
    assert (await client.get("/words/search-limits")).json()["searches_left"]["es"] is None


async def test_todays_examples_are_shared_by_everyone(client, make_client, examples_on, monkeypatch):
    monkeypatch.setattr(settings, "daily_examples_per_language", 1)
    monkeypatch.setattr(settings, "examples_per_language", 5)
    assert (await generate(client)).status_code == 200

    other = make_client()
    await signup(other)
    refused = await generate(other)

    assert refused.status_code == 429
    assert refused.json()["detail"].startswith("The demo's examples for today are used up")
    assert 0 < int(refused.headers["retry-after"]) <= 24 * 60 * 60
    assert len(MOCK.requests) == 1
    assert await examples_left(other) == 5  # the refused one didn't use the account's own


async def test_too_many_in_a_minute_is_429_per_account(client, make_client, examples_on, monkeypatch):
    monkeypatch.setattr(settings, "example_requests_per_minute", 2)
    monkeypatch.setattr(settings, "examples_per_language", 5)
    assert (await generate(client)).status_code == 200
    assert (await generate(client)).status_code == 200

    refused = await generate(client)

    assert refused.status_code == 429
    assert 0 < int(refused.headers["retry-after"]) <= 60
    assert await examples_left(client) == 3  # not counted
    other = make_client()
    await signup(other)
    assert (await generate(other)).status_code == 200


async def test_limits_are_none_where_examples_arent_limited(client, examples_on):
    assert (await client.get("/examples/limits")).json() == {
        "limit": None,
        "examples_left": {language: None for language in settings.enabled_languages},
    }
