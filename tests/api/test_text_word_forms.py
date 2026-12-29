# tests/api/test_text_word_forms.py
"""A word form filled by AI from a phrase in a text (POST /texts/word-form), with the mock Cloudflare."""

import pytest

from core.example_engine import ExampleEngine
from examples.base import ExampleGeneratorBusyError, ExampleGeneratorError, ExampleGeneratorTimeoutError
from examples.generators import EXAMPLE_GENERATORS
from settings import settings

pytestmark = pytest.mark.anyio

MOCK = EXAMPLE_GENERATORS[ExampleEngine.CLOUDFLARE]
SENTENCE = "¡Vaya día de perros!"


@pytest.fixture
def ai_on(monkeypatch):
    monkeypatch.setattr(settings, "texts_enabled", True)
    monkeypatch.setattr(settings, "example_generators", [ExampleEngine.CLOUDFLARE])
    monkeypatch.setattr(MOCK, "requests", [])


async def fill(client, **fields):
    body = {"language": "es", "selection": "día de perros", "sentence": SENTENCE} | fields
    return await client.post("/texts/word-form", json=body)


# --------------------------------------------------------------------------- #
# Off, signed out, bad input
# --------------------------------------------------------------------------- #


async def test_off_by_default_is_404(client):
    assert (await fill(client)).status_code == 404


async def test_texts_off_is_404_even_with_ai(client, ai_on, monkeypatch):
    monkeypatch.setattr(settings, "texts_enabled", False)
    assert (await fill(client)).status_code == 404


async def test_no_ai_engine_is_404(client, ai_on, monkeypatch):
    monkeypatch.setattr(settings, "example_generators", [])
    assert (await fill(client)).status_code == 404
    assert MOCK.requests == []


async def test_signed_out_is_401(make_client, ai_on):
    assert (await fill(make_client())).status_code == 401


@pytest.mark.parametrize(
    "fields",
    [
        {"selection": "   "},
        {"selection": "d" * 101, "sentence": "d" * 101},
        {"sentence": "¡Vaya " + "x" * 495 + " día de perros!"},
        {"selection": "día de gatos"},  # not in its sentence
        {"selection": "<script>", "sentence": "<script>"},
        {"selection": "1999", "sentence": "En 1999."},
        {"rejected_definition": "d" * 301},
        {"language": "fr"},
    ],
    ids=[
        "blank",
        "selection too long",
        "sentence too long",
        "not in sentence",
        "symbols",
        "no letters",
        "rejected too long",
        "language",
    ],
)
async def test_bad_input_is_422_and_never_reaches_the_ai(client, ai_on, fields):
    assert (await fill(client, **fields)).status_code == 422
    assert MOCK.requests == []


async def test_a_language_the_deployment_doesnt_offer_is_422(client, ai_on, monkeypatch):
    monkeypatch.setattr(settings, "enabled_languages", ["en", "es"])
    assert (await fill(client, language="ko", selection="진땀을 뺐어요", sentence="진땀을 뺐어요.")).status_code == 422


# --------------------------------------------------------------------------- #
# Filling
# --------------------------------------------------------------------------- #


async def test_a_spanish_phrase_gets_its_meaning_and_the_sentences_translation(client, ai_on):
    response = await fill(client)

    assert response.status_code == 200, response.text
    assert response.json() == {
        "name": "día de perros",
        "fl": "idiom",
        "definition": "a miserable day, with awful weather or bad luck (informal)",
        "translation": "What a lousy day.",
    }
    [request] = MOCK.requests
    assert SENTENCE in request["messages"][-1]["content"]


async def test_a_selection_across_a_line_break_and_in_another_case_is_in_its_sentence(client, ai_on):
    response = await fill(client, selection="Día de\nperros", sentence="¡Vaya día de\nperros!")
    assert response.status_code == 200, response.text


async def test_an_english_phrase_has_no_translation(client, ai_on):
    response = await fill(client, language="en", selection="beat the case", sentence="Pete beat the case")
    assert response.json()["translation"] is None


async def test_a_rejected_meaning_asks_for_another(client, ai_on):
    first = (await fill(client)).json()

    again = await fill(client, rejected_definition=first["definition"])

    assert again.json()["definition"] != first["definition"]
    assert first["definition"] in MOCK.requests[-1]["messages"][-1]["content"]


async def test_nothing_is_saved(client, ai_on):
    await fill(client)
    assert (await client.get("/words/names", params={"language": "es"})).json() == []


async def test_no_usable_form_is_422(client, ai_on):
    response = await fill(client, selection="unfillable", sentence="Esto es unfillable.")

    assert response.status_code == 422
    assert response.json()["detail"].startswith("Couldn't fill the form")


@pytest.mark.parametrize(
    ("error", "status"),
    [
        (ExampleGeneratorBusyError("Cloudflare is busy"), 503),
        (ExampleGeneratorTimeoutError("Cloudflare timed out"), 504),
        (ExampleGeneratorError("Cloudflare answered with status 401"), 502),
    ],
)
async def test_an_ai_that_doesnt_answer_is_never_a_500(client, ai_on, monkeypatch, error, status):
    async def request(body):
        raise error

    monkeypatch.setattr(MOCK, "_request", request)

    response = await fill(client)

    assert response.status_code == status
    assert "Cloudflare" not in response.json()["detail"]


async def test_the_config_says_whether_texts_have_ai(make_client, monkeypatch):
    client = make_client()

    async def texts_ai():
        return (await client.get("/auth/config")).json()["texts_ai"]

    assert await texts_ai() is False
    monkeypatch.setattr(settings, "texts_enabled", True)
    assert await texts_ai() is False  # no engine
    monkeypatch.setattr(settings, "example_generators", [ExampleEngine.CLOUDFLARE])
    assert await texts_ai() is True
    monkeypatch.setattr(settings, "texts_enabled", False)
    assert await texts_ai() is False
