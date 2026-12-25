# tests/api/test_texts.py
"""Texts: saved, listed without bodies, edited and deleted, only by their owner."""

import pytest

from settings import settings
from tests.api.conftest import signup
from texts.schemas import MAX_BODY_LENGTH, MAX_TITLE_LENGTH, PREVIEW_LENGTH

pytestmark = pytest.mark.anyio

BODY = "¿Qué pasa?\nNada, aquí estamos.\n"


@pytest.fixture(autouse=True)
def texts_on(monkeypatch):
    monkeypatch.setattr(settings, "texts_enabled", True)


async def create_text(client, body: str = BODY, *, language: str = "es", **fields) -> dict:
    response = await client.post("/texts", json={"language": language, "body": body, **fields})
    assert response.status_code == 201, response.text
    return response.json()


async def test_a_saved_text_is_returned_as_pasted(client):
    created = await create_text(client, title="  Berlín, episodio 1 ")

    fetched = (await client.get(f"/texts/{created['id']}")).json()

    assert fetched == created
    assert (fetched["title"], fetched["language"], fetched["body"]) == ("Berlín, episodio 1", "es", BODY)
    assert fetched["created_at"] == fetched["updated_at"]


@pytest.mark.parametrize("title", [None, "", "   "])
async def test_a_blank_title_is_no_title(client, title):
    assert (await create_text(client, title=title))["title"] is None


async def test_the_list_has_previews_and_lengths_but_no_bodies_newest_first(client):
    long_body = "palabra " * 20
    older = await create_text(client, long_body)
    newer = await create_text(client, "Hola", title="Corto")

    listed = (await client.get("/texts")).json()

    assert [text["id"] for text in listed] == [newer["id"], older["id"]]
    assert "body" not in listed[0]
    assert listed[1] == {
        "id": older["id"],
        "title": None,
        "preview": long_body[:PREVIEW_LENGTH],
        "language": "es",
        "length": len(long_body),
        "created_at": older["created_at"],
        "updated_at": older["updated_at"],
    }


async def test_the_list_counts_characters_not_bytes(client):
    await create_text(client, "가" * 100, language="ko")

    [listed] = (await client.get("/texts")).json()

    assert (listed["preview"], listed["length"]) == ("가" * PREVIEW_LENGTH, 100)


async def test_the_list_filters_by_language(client):
    spanish = await create_text(client, language="es")
    english = await create_text(client, "Hello there", language="en")

    assert [text["id"] for text in (await client.get("/texts", params={"language": "en"})).json()] == [english["id"]]
    assert [text["id"] for text in (await client.get("/texts", params={"language": "es"})).json()] == [spanish["id"]]


async def test_edit_changes_only_the_fields_sent(client):
    created = await create_text(client, title="Old")

    response = await client.patch(f"/texts/{created['id']}", json={"body": "Nuevo texto"})

    assert response.status_code == 200, response.text
    edited = response.json()
    assert (edited["title"], edited["body"]) == ("Old", "Nuevo texto")
    assert edited["updated_at"] >= created["updated_at"]
    assert (await client.get(f"/texts/{created['id']}")).json() == edited


async def test_a_null_title_removes_it(client):
    created = await create_text(client, title="Old")

    edited = (await client.patch(f"/texts/{created['id']}", json={"title": None})).json()

    assert (edited["title"], edited["body"]) == (None, BODY)


async def test_delete_removes_only_that_text(client):
    kept = await create_text(client)
    deleted = await create_text(client)

    assert (await client.delete(f"/texts/{deleted['id']}")).status_code == 204

    assert (await client.get(f"/texts/{deleted['id']}")).status_code == 404
    assert [text["id"] for text in (await client.get("/texts")).json()] == [kept["id"]]


async def test_another_users_text_is_not_found(client, make_client):
    text = await create_text(client)
    other = make_client()
    await signup(other)

    assert (await other.get("/texts")).json() == []
    assert (await other.get(f"/texts/{text['id']}")).status_code == 404
    assert (await other.patch(f"/texts/{text['id']}", json={"body": "mine now"})).status_code == 404
    assert (await other.delete(f"/texts/{text['id']}")).status_code == 404
    assert (await client.get(f"/texts/{text['id']}")).json() == text


async def test_a_missing_text_is_not_found(client):
    assert (await client.get("/texts/999999")).status_code == 404
    assert (await client.patch("/texts/999999", json={"title": "x"})).status_code == 404
    assert (await client.delete("/texts/999999")).status_code == 404


async def test_the_longest_body_and_title_are_accepted(client):
    text = await create_text(client, "a" * MAX_BODY_LENGTH, title="t" * MAX_TITLE_LENGTH)

    assert (len(text["body"]), len(text["title"])) == (MAX_BODY_LENGTH, MAX_TITLE_LENGTH)


@pytest.mark.parametrize(
    "fields",
    [
        {"body": ""},
        {"body": " \n\t "},
        {"body": "a" * (MAX_BODY_LENGTH + 1)},
        {"title": "t" * (MAX_TITLE_LENGTH + 1)},
        {"language": "xx"},
    ],
    ids=["empty", "blank", "body too long", "title too long", "unknown language"],
)
async def test_create_rejects_invalid_texts(client, fields):
    response = await client.post("/texts", json={"language": "es", "body": BODY} | fields)

    assert response.status_code == 422


async def test_create_rejects_a_language_the_deployment_doesnt_offer(client, monkeypatch):
    monkeypatch.setattr(settings, "enabled_languages", ["en"])

    assert (await client.post("/texts", json={"language": "es", "body": BODY})).status_code == 422


@pytest.mark.parametrize(
    "fields",
    [{"body": None}, {"body": ""}, {"body": "a" * (MAX_BODY_LENGTH + 1)}, {"title": "t" * (MAX_TITLE_LENGTH + 1)}],
    ids=["null body", "empty body", "body too long", "title too long"],
)
async def test_edit_rejects_invalid_fields_and_changes_nothing(client, fields):
    text = await create_text(client)

    assert (await client.patch(f"/texts/{text['id']}", json=fields)).status_code == 422
    assert (await client.get(f"/texts/{text['id']}")).json() == text


async def test_every_route_needs_a_session(make_client):
    anonymous = make_client()

    assert (await anonymous.get("/texts")).status_code == 401
    assert (await anonymous.post("/texts", json={"language": "es", "body": BODY})).status_code == 401


async def test_every_route_is_not_found_when_texts_are_off(client, monkeypatch):
    text = await create_text(client)
    monkeypatch.setattr(settings, "texts_enabled", False)

    responses = [
        await client.get("/texts"),
        await client.post("/texts", json={"language": "es", "body": BODY}),
        await client.get(f"/texts/{text['id']}"),
        await client.patch(f"/texts/{text['id']}", json={"title": "x"}),
        await client.delete(f"/texts/{text['id']}"),
    ]

    assert [response.status_code for response in responses] == [404] * 5


async def test_nul_characters_are_removed(client):
    """PostgreSQL can't store U+0000, so requests drop it (without that, this was a 500)."""
    created = await create_text(client, "Ho\x00la\n", title="\x00\x00")

    edited = await client.patch(f"/texts/{created['id']}", json={"title": "Tí\x00tulo", "body": "Adi\x00ós"})

    assert (created["title"], created["body"]) == (None, "Hola\n")
    assert edited.status_code == 200, edited.text
    assert (edited.json()["title"], edited.json()["body"]) == ("Título", "Adiós")


async def test_a_body_of_only_nul_characters_is_empty(client):
    text = await create_text(client)

    created = await client.post("/texts", json={"language": "es", "body": "\x00\x00"})
    edited = await client.patch(f"/texts/{text['id']}", json={"body": "\x00"})

    assert (created.status_code, edited.status_code) == (422, 422)


async def test_nul_characters_dont_count_towards_the_limit(client):
    text = await create_text(client, "a" * MAX_BODY_LENGTH + "\x00")

    assert len(text["body"]) == MAX_BODY_LENGTH
