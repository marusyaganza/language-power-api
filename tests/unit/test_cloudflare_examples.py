# tests/unit/test_cloudflare_examples.py
"""Cloudflare example generation: what is sent, the retry, and failures (HTTP faked)."""

import json

import httpx
import pytest

from core.language import Language
from examples.base import (
    ExampleGeneratorBusyError,
    ExampleGeneratorError,
    ExampleGeneratorTimeoutError,
    ExampleRefusedError,
    GeneratedExample,
)
from examples.cloudflare import MODEL, CloudflareExampleGenerator
from examples.mock import MockCloudflareExampleGenerator
from examples.prompt import MAX_INPUT_LENGTH

pytestmark = pytest.mark.anyio

ACCOUNT_ID = "account-0123"
TOKEN = "token-secret"


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
def serve(monkeypatch):
    """Answer Cloudflare's requests with these handlers, one per request; returns the requests sent."""
    real_client = httpx.AsyncClient
    sent: list[httpx.Request] = []

    def _serve(*handlers):
        queue = list(handlers)

        def handler(request: httpx.Request) -> httpx.Response:
            sent.append(request)
            return queue.pop(0)(request)

        monkeypatch.setattr(
            httpx, "AsyncClient", lambda **kwargs: real_client(transport=httpx.MockTransport(handler), **kwargs)
        )
        return sent

    return _serve


def completion(content, finish_reason="stop"):
    body = {"choices": [{"message": {"role": "assistant", "content": content}, "finish_reason": finish_reason}]}
    return lambda request: httpx.Response(200, json=body)


GOOD = completion(json.dumps({"text": "Nos sentamos en el banco.", "translation": "We sat on the bench."}))


def timeout(request):
    raise httpx.ReadTimeout("boom", request=request)


def cloudflare() -> CloudflareExampleGenerator:
    return CloudflareExampleGenerator(ACCOUNT_ID, TOKEN)


async def generate(generator=None, **kwargs):
    args = {"name": "banco", "language": Language.ES, "fl": "noun", "definition": "bench"} | kwargs
    return await (generator or cloudflare()).generate(**args)


async def test_a_request_goes_to_the_account_with_the_token_and_without_thinking(serve):
    requests = serve(GOOD)

    assert await generate() == GeneratedExample("Nos sentamos en el banco.", "We sat on the bench.")
    [request] = requests
    assert str(request.url) == f"https://api.cloudflare.com/client/v4/accounts/{ACCOUNT_ID}/ai/v1/chat/completions"
    assert request.headers["authorization"] == f"Bearer {TOKEN}"
    body = json.loads(request.content)
    assert (body["model"], body["max_tokens"]) == (MODEL, 150)
    assert body["chat_template_kwargs"] == {"enable_thinking": False}


async def test_user_text_is_capped_and_only_the_last_three_examples_are_sent(serve):
    requests = serve(GOOD)
    existing = ["Uno en el banco.", "  ", "Dos en el banco.", "Tres en el banco.", "Cuatro " + "x" * 400]

    await generate(definition="d" * 1000, existing_examples=existing)

    entry = json.loads(json.loads(requests[0].content)["messages"][1]["content"])
    assert entry["definition"] == "d" * MAX_INPUT_LENGTH
    assert entry["existing_examples"] == ["Dos en el banco.", "Tres en el banco.", ("Cuatro " + "x" * 400)[:300]]


async def test_a_timeout_is_tried_once_more(serve):
    requests = serve(timeout, GOOD)

    assert (await generate()).text == "Nos sentamos en el banco."
    assert len(requests) == 2


@pytest.mark.parametrize("second", [timeout, lambda request: httpx.Response(408)], ids=["timeout", "408"])
async def test_two_timeouts_fail(serve, second):
    serve(timeout, second)

    with pytest.raises(ExampleGeneratorTimeoutError):
        await generate()


async def test_other_failures_are_not_tried_again(serve):
    requests = serve(lambda request: httpx.Response(429, json={"errors": [{"code": 3040}]}), GOOD)

    with pytest.raises(ExampleGeneratorBusyError, match="busy"):
        await generate()
    assert len(requests) == 1


async def test_the_days_allowance_used_up_says_so(serve):
    serve(lambda request: httpx.Response(429, json={"errors": [{"code": 3036, "message": "used up"}]}))

    with pytest.raises(ExampleGeneratorBusyError, match="free allowance"):
        await generate()


def _raise(exc_type):
    def handler(request):
        raise exc_type("boom", request=request)

    return handler


@pytest.mark.parametrize(
    ("handler", "error"),
    [
        (lambda request: httpx.Response(429, text="Too Many Requests"), ExampleGeneratorBusyError),
        (_raise(httpx.ConnectError), ExampleGeneratorError),
        (lambda request: httpx.Response(401, json={"errors": [{"code": 10000}]}), ExampleGeneratorError),
        (lambda request: httpx.Response(403, json={"errors": [{"code": 5035}]}), ExampleGeneratorError),
        (lambda request: httpx.Response(500, text="Internal Server Error"), ExampleGeneratorError),
        (lambda request: httpx.Response(200, text="not json"), ExampleGeneratorError),
        (lambda request: httpx.Response(200, json={"choices": []}), ExampleGeneratorError),
        (completion("I can't help with that."), ExampleRefusedError),
        (completion('{"text": "Nos sentamos en el', "length"), ExampleRefusedError),
        (completion(None), ExampleRefusedError),
    ],
    ids=[
        "429-text",
        "connect-error",
        "401",
        "403-paid-model",
        "500",
        "text",
        "no-choices",
        "refusal",
        "cut-off",
        "null",
    ],
)
async def test_failures_raise_example_errors_without_the_token_or_account(serve, handler, error):
    serve(handler)

    with pytest.raises(error) as excinfo:
        await generate()

    # httpx's own messages contain the URL, and the URL contains the account id.
    assert TOKEN not in str(excinfo.value) and ACCOUNT_ID not in str(excinfo.value)
    assert excinfo.value.__cause__ is None


async def test_the_stems_let_an_irregular_form_through(serve):
    serve(completion('{"text": "She gave up the piano.", "translation": null}'))

    example = await generate(name="give up", language=Language.EN, stems=["give up", "gave up"])

    assert example == GeneratedExample("She gave up the piano.", None)


async def test_the_mock_writes_a_new_sentence_for_each_click():
    mock = MockCloudflareExampleGenerator()

    first = await generate(mock, name="부엌", language=Language.KO)
    second = await generate(mock, name="부엌", language=Language.KO, existing_examples=[first.text])

    assert first != second and first.translation and second.translation
    assert len(mock.requests) == 2


async def test_the_mock_refuses_its_refused_words():
    with pytest.raises(ExampleRefusedError):
        await generate(MockCloudflareExampleGenerator(), name="unwritable", language=Language.EN)


# --------------------------------------------------------------------------- #
# Word forms
# --------------------------------------------------------------------------- #

FORM = {"name": "beat the case", "fl": "idiom", "definition": "to be found not guilty (slang)", "translation": None}


async def fill(generator=None, selection="beat the case", **kwargs):
    args = {"language": Language.EN, "selection": selection, "sentence": f"Pete {selection}, he pleaded insane"}
    return await (generator or cloudflare()).word_form(**(args | kwargs))


async def test_a_word_form_is_asked_for_with_its_own_length_and_temperature(serve):
    requests = serve(completion(json.dumps(FORM)))

    form = await fill()

    assert (form.name, form.fl, form.definition, form.translation) == tuple(FORM.values())
    body = json.loads(requests[0].content)
    assert (body["model"], body["max_tokens"], body["temperature"]) == (MODEL, 200, 0.2)
    assert body["chat_template_kwargs"] == {"enable_thinking": False}


async def test_a_word_form_in_a_fence_after_a_timeout(serve):
    requests = serve(timeout, completion(f"```json\n{json.dumps(FORM)}\n```"))

    assert (await fill()).name == "beat the case"
    assert len(requests) == 2


@pytest.mark.parametrize(
    "content",
    ["I can't help with that.", json.dumps(FORM | {"definition": ""})],
    ids=["no JSON", "no definition"],
)
async def test_a_word_form_without_a_usable_answer_is_refused(serve, content):
    serve(completion(content))
    with pytest.raises(ExampleRefusedError):
        await fill()


async def test_a_word_form_cut_off_is_refused(serve):
    serve(completion('{"name": "beat the case", "fl": "idi', finish_reason="length"))
    with pytest.raises(ExampleRefusedError):
        await fill()


async def test_the_mock_fills_forms_from_its_table_and_makes_up_the_rest():
    mock = MockCloudflareExampleGenerator()

    assert (await fill(mock)).definition == "to be found not guilty, or have a charge dropped (slang)"
    korean = await fill(mock, language=Language.KO, selection="눈치를 봤어", sentence="계속 눈치를 봤어.")
    assert (korean.name, korean.fl, korean.translation) == ("눈치를 봤어", "phrase", "The sentence in English (mock).")
    redo = await fill(mock, rejected_definition=FORM["definition"])
    assert redo.definition != FORM["definition"]
    with pytest.raises(ExampleRefusedError):
        await fill(mock, selection="unfillable")


# --------------------------------------------------------------------------- #
# Translating an example
# --------------------------------------------------------------------------- #


async def translate(generator=None, **kwargs):
    args = {
        "name": "banco",
        "language": Language.ES,
        "fl": "noun",
        "definitions": ["bank", "bench"],
        "text": "Nos sentamos en un banco del parque.",
    }
    return await (generator or cloudflare()).translate(**(args | kwargs))


async def test_a_translation_is_asked_for_with_its_own_length_and_temperature(serve):
    requests = serve(completion(json.dumps({"translation": "We sat on a park  bench."})))

    assert await translate() == "We sat on a park bench."
    body = json.loads(requests[0].content)
    assert (body["model"], body["max_tokens"], body["temperature"]) == (MODEL, 200, 0.2)
    assert json.loads(body["messages"][1]["content"])["definitions"] == ["bank", "bench"]


async def test_a_translation_in_a_fence_after_a_timeout(serve):
    requests = serve(timeout, completion('```json\n{"translation": "We sat on a park bench."}\n```'))

    assert await translate() == "We sat on a park bench."
    assert len(requests) == 2


@pytest.mark.parametrize(
    "content",
    ["I can't help with that.", '{"translation": ""}', '{"translation": "공원 벤치에 앉았어요."}'],
    ids=["no JSON", "empty", "not English"],
)
async def test_a_translation_without_a_usable_answer_is_refused(serve, content):
    serve(completion(content))
    with pytest.raises(ExampleRefusedError):
        await translate()


async def test_the_mock_translates_from_its_table_makes_up_the_rest_and_refuses_its_refused_words():
    mock = MockCloudflareExampleGenerator()

    assert await translate(mock) == "We sat on a park bench."
    korean = await translate(mock, name="차", language=Language.KO, definitions=["car"], text="차가 막혀요.")
    assert korean == "The example in English (mock)."
    assert await translate(mock, rejected="We sat on a park bench.") == "Another translation of the example (mock)."
    with pytest.raises(ExampleRefusedError):
        await translate(mock, name="unwritable")
