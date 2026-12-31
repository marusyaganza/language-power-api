# tests/api/test_example_translation.py
"""An example translated into English by AI (POST /examples/translate), with the mock Cloudflare."""

import json

import pytest

from core.example_engine import ExampleEngine
from core.language import Language
from examples.base import ExampleGeneratorBusyError, ExampleGeneratorError, ExampleGeneratorTimeoutError
from examples.generators import EXAMPLE_GENERATORS
from settings import settings

pytestmark = pytest.mark.anyio

MOCK = EXAMPLE_GENERATORS[ExampleEngine.CLOUDFLARE]
BENCH = "Nos sentamos en un banco del parque."


@pytest.fixture
def translation_on(monkeypatch):
    monkeypatch.setattr(settings, "example_generators", [ExampleEngine.CLOUDFLARE])
    monkeypatch.setattr(settings, "example_translation", True)
    monkeypatch.setattr(MOCK, "requests", [])


async def translate(client, **fields):
    body = {"name": "banco", "language": "es", "fl": "noun", "definitions": ["bank", "bench"], "text": BENCH}
    return await client.post("/examples/translate", json=body | fields)


def sent() -> dict:
    """What the last request to the AI had in its user message."""
    return json.loads(MOCK.requests[-1]["messages"][-1]["content"])


# --------------------------------------------------------------------------- #
# Off, signed out, bad input
# --------------------------------------------------------------------------- #


async def test_off_by_default_is_404(client):
    assert (await translate(client)).status_code == 404


async def test_off_with_example_generation_on_is_404(client, translation_on, monkeypatch):
    monkeypatch.setattr(settings, "example_translation", False)
    assert (await translate(client)).status_code == 404


async def test_no_ai_engine_is_404(client, translation_on, monkeypatch):
    monkeypatch.setattr(settings, "example_generators", [])
    assert (await translate(client)).status_code == 404


async def test_signed_out_is_401(make_client, translation_on):
    assert (await translate(make_client())).status_code == 401


@pytest.mark.parametrize(
    "fields",
    [
        {"language": "en", "name": "bench", "text": "We sat on a bench."},
        {"name": "  "},
        {"name": "b" * 101},
        {"text": " "},
        {"text": "a" * 501},
        {"definitions": ["bench"] * 11},
        {"definitions": ["b" * 1001]},
        {"rejected": "r" * 501},
        {"language": "fr"},
    ],
    ids=[
        "english",
        "blank name",
        "long name",
        "blank text",
        "long text",
        "11 definitions",
        "long definition",
        "long rejected",
        "unknown language",
    ],
)
async def test_bad_input_is_422_and_never_reaches_the_ai(client, translation_on, fields):
    assert (await translate(client, **fields)).status_code == 422
    assert MOCK.requests == []


async def test_a_language_the_deployment_doesnt_offer_is_422(client, translation_on, monkeypatch):
    monkeypatch.setattr(settings, "enabled_languages", [Language.EN, Language.ES])

    response = await translate(client, name="차", language="ko", definitions=["car"], text="차 한잔 하실래요?")

    assert response.status_code == 422
    assert MOCK.requests == []


# --------------------------------------------------------------------------- #
# Translating
# --------------------------------------------------------------------------- #


async def test_a_spanish_example_is_translated_with_its_words_definitions(client, translation_on):
    response = await translate(client)

    assert response.status_code == 200
    assert response.json() == {"translation": "We sat on a park bench."}
    assert sent() == {
        "word": "banco",
        "language": "Spanish",
        "part_of_speech": "noun",
        "definitions": ["bank", "bench"],
        "sentence": BENCH,
    }


async def test_a_korean_example_is_translated(client, translation_on):
    response = await translate(
        client, name="차", language="ko", fl="명사", definitions=["car"], text="차 한잔 하실래요?"
    )

    assert response.json() == {"translation": "Would you like a cup of tea?"}


async def test_a_word_without_definitions_yet_is_translated(client, translation_on):
    """The form may not have a definition yet."""
    response = await translate(client, definitions=[], fl="")

    assert response.status_code == 200
    assert sent()["definitions"] == []


async def test_a_rejected_translation_asks_for_another(client, translation_on):
    first = (await translate(client)).json()["translation"]

    again = await translate(client, rejected=first)

    assert again.json()["translation"] != first
    assert sent()["rejected_translation"] == first


async def test_nul_characters_are_removed(client, translation_on):
    response = await translate(client, text=BENCH.replace("banco", "ban\u0000co"))

    assert response.json() == {"translation": "We sat on a park bench."}


async def test_no_usable_translation_is_422(client, translation_on):
    response = await translate(client, name="unwritable")

    assert response.status_code == 422
    assert response.json()["detail"] == "Couldn't translate this example"


@pytest.mark.parametrize(
    ("error", "status"),
    [
        (ExampleGeneratorBusyError("Cloudflare is busy"), 503),
        (ExampleGeneratorTimeoutError("Cloudflare timed out"), 504),
        (ExampleGeneratorError("Cloudflare answered with status 401"), 502),
    ],
)
async def test_an_ai_that_doesnt_answer_is_never_a_500(client, translation_on, monkeypatch, error, status):
    async def request(body):
        raise error

    monkeypatch.setattr(MOCK, "_request", request)

    response = await translate(client)

    assert response.status_code == status
    assert "Cloudflare" not in response.json()["detail"]


async def test_example_generation_limits_dont_count_translations(client, translation_on, monkeypatch):
    """Example generation's demo limits are its own; translation runs only where they're unset anyway."""
    monkeypatch.setattr(settings, "examples_per_language", 1)

    for _ in range(2):
        assert (await translate(client)).status_code == 200
    assert (await client.get("/examples/limits")).json()["examples_left"]["es"] == 1
