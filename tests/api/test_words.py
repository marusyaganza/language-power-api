# tests/api/test_words.py
import pytest
from sqlalchemy.exc import IntegrityError

from dictionary.base import DictionaryError, DictionaryProvider, SearchResult
from dictionary.entry import DictionaryEntry
from dictionary.providers import PROVIDERS
from tests.api.conftest import save_word, signup
from words import service as words_service
from words.schemas import MAX_NOTES_LENGTH, MAX_QUERY_LENGTH, WordCreate

pytestmark = pytest.mark.anyio

EXAMPLE = {"text": "mi casa", "translation": "my house"}


async def test_saved_word_comes_back_with_examples(client):
    # Regression: after commit the examples used to be expired, and
    # serializing them raised MissingGreenlet (a 500 after the word was saved).
    saved = await save_word(client, "casa", examples=[EXAMPLE])
    assert saved["examples"] == [EXAMPLE]

    page = (await client.get("/words/vocabulary", params={"language": "es"})).json()
    assert page["total"] == 1
    assert page["items"][0]["id"] == saved["id"]
    assert page["items"][0]["examples"] == [EXAMPLE]


async def test_the_offensive_label_is_saved(client):
    saved = await save_word(client, "casa", offensive=True)
    assert saved["offensive"] is True
    plain = await save_word(client, "mesa")
    assert plain["offensive"] is False


async def test_saving_the_same_word_twice_conflicts(client):
    await save_word(client, "casa")
    response = await client.post(
        "/words/save",
        json={
            "uuid": "uuid-casa",
            "name": "casa",
            "language": "es",
            "fl": "noun",
            "defs": ["house"],
        },
    )
    assert response.status_code == 409
    assert response.json() == {"detail": "Word already saved"}


async def test_other_database_errors_are_not_reported_as_already_saved(client, db):
    # Validation stops a bad gender before the service, so build the payload unvalidated.
    user_id = (await client.get("/auth/me")).json()["id"]
    payload = WordCreate.model_construct(uuid="uuid-x", name="x", language="es", fl="noun", defs=["x"], gender="neuter")
    with pytest.raises(IntegrityError) as excinfo:
        await words_service.save_word(db, user_id, payload)
    assert "ck_words_gender" in str(excinfo.value)


# --------------------------------------------------------------------------- #
# Editing
# --------------------------------------------------------------------------- #


async def test_edit_replaces_examples_and_accepts_null_translations(client):
    word = await save_word(client, "casa", examples=[EXAMPLE])
    response = await client.patch(
        f"/words/{word['id']}",
        json={
            "examples": [{"text": "a", "translation": None}, {"text": "b", "translation": ""}],
        },
    )
    assert response.status_code == 200, response.text
    assert response.json()["examples"] == [
        {"text": "a", "translation": None},
        {"text": "b", "translation": None},
    ]


async def test_edit_changes_only_the_fields_sent(client):
    word = await save_word(
        client,
        "casa",
        defs=["house"],
        audio_url="https://a/casa.mp3",
        img_url="https://i/casa.png",
        img_desc="a house",
        examples=[EXAMPLE],
    )
    edited = (await client.patch(f"/words/{word['id']}", json={"audio_url": None})).json()
    assert edited["audio_url"] is None
    assert edited["defs"] == ["house"]
    assert edited["img_url"] == "https://i/casa.png"
    assert edited["img_desc"] == "a house"
    assert edited["examples"] == [EXAMPLE]


async def test_new_image_clears_the_old_description(client):
    word = await save_word(client, "casa", img_url="https://i/old.png", img_desc="the old image")
    edited = (await client.patch(f"/words/{word['id']}", json={"img_url": "https://i/new.png"})).json()
    assert edited["img_url"] == "https://i/new.png"
    assert edited["img_desc"] is None

    described = (
        await client.patch(
            f"/words/{word['id']}",
            json={
                "img_url": "https://i/newer.png",
                "img_desc": "the newer image",
            },
        )
    ).json()
    assert described["img_desc"] == "the newer image"


async def test_sending_the_same_image_again_keeps_its_description(client):
    word = await save_word(client, "casa", img_url="https://i/old.png", img_desc="the old image")

    edited = (await client.patch(f"/words/{word['id']}", json={"img_url": "https://i/old.png"})).json()

    assert edited["img_desc"] == "the old image"


GALORE_NOTE = "It comes after the noun:\nbargains galore, prizes galore."


async def test_notes_and_etymology_are_saved_edited_and_cleared(client):
    word = await save_word(client, "casa", notes=GALORE_NOTE, etymology="")
    assert (word["notes"], word["etymology"]) == (GALORE_NOTE, None)  # line breaks kept; empty is null

    edited = (await client.patch(f"/words/{word['id']}", json={"etymology": "from Latin casa, hut"})).json()
    assert (edited["notes"], edited["etymology"]) == (GALORE_NOTE, "from Latin casa, hut")

    cleared = (await client.patch(f"/words/{word['id']}", json={"notes": "  ", "etymology": None})).json()
    assert (cleared["notes"], cleared["etymology"]) == (None, None)

    page = (await client.get("/words/vocabulary", params={"language": "es"})).json()
    assert page["items"][0]["notes"] is None


async def test_too_long_notes_are_rejected(client):
    word = await save_word(client, "casa")
    response = await client.patch(f"/words/{word['id']}", json={"notes": "x" * (MAX_NOTES_LENGTH + 1)})
    assert response.status_code == 422


async def test_edit_cannot_remove_every_definition(client):
    word = await save_word(client, "casa")
    response = await client.patch(f"/words/{word['id']}", json={"defs": [" "]})
    assert response.status_code == 422


async def test_delete_word(client):
    word = await save_word(client, "casa", examples=[EXAMPLE])
    assert (await client.delete(f"/words/{word['id']}")).status_code == 204
    assert (await client.delete(f"/words/{word['id']}")).status_code == 404
    assert (await client.get("/words/vocabulary", params={"language": "es"})).json()["total"] == 0


async def test_other_users_words_are_invisible(client, make_client):
    word = await save_word(client, "casa")

    other = make_client()
    await signup(other)
    assert (await other.patch(f"/words/{word['id']}", json={"defs": ["x"]})).status_code == 404
    assert (await other.delete(f"/words/{word['id']}")).status_code == 404
    assert (await other.get("/words/vocabulary", params={"language": "es"})).json()["total"] == 0

    # The owner still has it, unchanged.
    page = (await client.get("/words/vocabulary", params={"language": "es"})).json()
    assert page["items"][0]["defs"] == word["defs"]


# --------------------------------------------------------------------------- #
# Vocabulary
# --------------------------------------------------------------------------- #


async def test_word_names_are_the_users_own_in_that_language_each_once(client, make_client):
    await save_word(client, "gato")
    await save_word(client, "banco", uuid="banco-1")
    await save_word(client, "banco", uuid="banco-2")  # homographs: two entries, one name
    await save_word(client, "a la larga")
    await save_word(client, "cat", language="en")
    other = make_client()
    await signup(other)
    await save_word(other, "perro")

    response = await client.get("/words/names", params={"language": "es"})
    assert response.status_code == 200
    assert response.json() == ["a la larga", "banco", "gato"]
    assert (await other.get("/words/names", params={"language": "es"})).json() == ["perro"]
    assert (await client.get("/words/names", params={"language": "ko"})).json() == []


async def test_word_names_need_a_session_and_a_language(client, make_client):
    assert (await make_client().get("/words/names", params={"language": "es"})).status_code == 401
    assert (await client.get("/words/names")).status_code == 422


async def test_vocabulary_search_sort_and_pages(client):
    names = [f"palabra{i:02}" for i in range(11)] + ["casa"]
    for name in names:
        await save_word(client, name)
    await save_word(client, "house", language="en")

    first = (await client.get("/words/vocabulary", params={"language": "es", "sort_by": "name"})).json()
    assert (first["total"], first["total_pages"], first["page_size"]) == (12, 2, 10)
    assert [w["name"] for w in first["items"]] == sorted(names)[:10]

    second = (
        await client.get(
            "/words/vocabulary",
            params={
                "language": "es",
                "sort_by": "name",
                "sort_order": "desc",
                "page": 2,
            },
        )
    ).json()
    assert [w["name"] for w in second["items"]] == sorted(names, reverse=True)[10:]

    found = (await client.get("/words/vocabulary", params={"language": "es", "query": "CAS"})).json()
    assert [w["name"] for w in found["items"]] == ["casa"]

    empty = (await client.get("/words/vocabulary", params={"language": "es", "query": "zzz"})).json()
    assert (empty["total"], empty["total_pages"], empty["items"]) == (0, 0, [])


@pytest.mark.parametrize(("query", "found"), [("_", []), ("%", ["100%"]), ("/", ["a/b"]), ("0%", ["100%"])])
async def test_vocabulary_search_treats_wildcards_as_text(client, query, found):
    # Regression: "_" and "%" were LIKE wildcards, so "_" matched every word.
    for name in ("casa", "100%", "a/b"):
        await save_word(client, name)
    page = (await client.get("/words/vocabulary", params={"language": "es", "query": query})).json()
    assert [w["name"] for w in page["items"]] == found


# --------------------------------------------------------------------------- #
# Dictionary search (mock providers, see tests/conftest.py)
# --------------------------------------------------------------------------- #


async def test_search_marks_saved_words(client):
    results = (await client.post("/words/search", json={"query": "vivir", "language": "es"})).json()
    entries = results["words"]
    assert {w["name"] for w in entries} >= {"vivir"}
    assert not any(w["saved"] for w in entries)

    first = entries[0]
    await save_word(client, first["name"], uuid=first["uuid"], defs=first["defs"])

    again = (await client.post("/words/search", json={"query": "vivir", "language": "es"})).json()
    saved = {w["uuid"]: w["saved"] for w in again["words"]}
    assert saved.pop(first["uuid"]) is True
    assert not any(saved.values())


async def test_search_is_not_a_get(client):
    # A GET would carry the SameSite=Lax cookie on a cross-site link and spend a search.
    response = await client.get("/words/search", params={"query": "vivir", "language": "es"})
    assert response.status_code == 405


async def test_search_without_mock_data_lists_the_queries_that_have_it(client):
    response = await client.post("/words/search", json={"query": "zzz", "language": "en"})
    assert response.status_code == 200
    assert response.json()["words"] == []
    assert response.json()["mock_queries"] == ["although", "brave", "cat", "journey", "wheel"]


async def test_search_texts_have_a_length_limit(client):
    too_long = "x" * (MAX_QUERY_LENGTH + 1)
    search = await client.post("/words/search", json={"query": too_long, "language": "en"})
    vocabulary = await client.get("/words/vocabulary", params={"query": too_long, "language": "en"})
    at_limit = await client.get("/words/vocabulary", params={"query": "x" * MAX_QUERY_LENGTH, "language": "en"})
    assert [search.status_code, vocabulary.status_code, at_limit.status_code] == [422, 422, 200]


async def test_an_unsupported_language_is_rejected_before_the_service(client):
    search = await client.post("/words/search", json={"query": "x", "language": "xx"})
    vocabulary = await client.get("/words/vocabulary", params={"language": "xx"})
    save = await client.post("/words/save", json={"name": "x", "language": "xx", "fl": "noun", "defs": ["x"]})
    assert [search.status_code, vocabulary.status_code, save.status_code] == [422, 422, 422]


class _AnoProvider(DictionaryProvider):
    """MW's order for "año": it is searched as "ano", so "ano" comes first."""

    async def _fetch_raw(self, query):
        return ["ano", "año", "bisiesto", "Año Nuevo"]

    def _parse(self, raw):
        entry = {"language": "es", "fl": "noun", "stems": [], "defs": ["x"]}
        return SearchResult(words=[DictionaryEntry(uuid=name, name=name, **entry) for name in raw])


async def test_search_lists_the_exact_word_first(client, monkeypatch):
    monkeypatch.setitem(PROVIDERS, "es", _AnoProvider())
    response = await client.post("/words/search", json={"query": "Año", "language": "es"})
    assert [w["name"] for w in response.json()["words"]] == ["año", "ano", "bisiesto", "Año Nuevo"]


class _BrokenProvider(DictionaryProvider):
    async def _fetch_raw(self, query):
        raise DictionaryError("MW answered with status 500")

    def _parse(self, raw):
        raise AssertionError("never reached")


async def test_search_when_the_dictionary_fails_is_a_503(client, monkeypatch):
    monkeypatch.setitem(PROVIDERS, "en", _BrokenProvider())
    response = await client.post("/words/search", json={"query": "wheel", "language": "en"})
    assert response.status_code == 503
    assert response.json() == {"detail": "Dictionary is unavailable, try again later"}


# Regression: an id outside PostgreSQL's integer range was a 500 ("integer out of range").
@pytest.mark.parametrize("word_id", [2**31, -(2**31) - 1, 0])
@pytest.mark.parametrize("method", ["patch", "delete"])
async def test_an_impossible_word_id_is_422(client, method, word_id):
    await save_word(client, "casa")
    kwargs = {"json": {"defs": ["x"]}} if method == "patch" else {}
    response = await getattr(client, method)(f"/words/{word_id}", **kwargs)
    assert response.status_code == 422


# PostgreSQL can't store U+0000, so requests drop it (without that, these were 500s).
NEW_WORD = {"uuid": "uuid-nul", "name": "casa", "language": "es", "fl": "noun", "defs": ["house"]}


async def test_nul_characters_are_removed_from_a_saved_word(client):
    payload = NEW_WORD | {
        "uuid": "uuid\x00-nul",
        "name": "ca\x00sa",
        "stems": ["\x00casas"],
        "defs": ["hou\x00se"],
        "examples": [{"text": "mi\x00 casa", "translation": "\x00"}],
        "notes": "\x00\x00",
    }

    response = await client.post("/words/save", json=payload)

    assert response.status_code == 201, response.text
    word = response.json()
    assert (word["uuid"], word["name"], word["stems"], word["defs"]) == ("uuid-nul", "casa", ["casas"], ["house"])
    # Blank once the NULs are gone: no translation and no notes, like an empty string.
    assert word["examples"] == [{"text": "mi casa", "translation": None}]
    assert word["notes"] is None


async def test_nul_characters_are_removed_from_an_edit(client):
    word = await save_word(client, "casa")

    response = await client.patch(f"/words/{word['id']}", json={"defs": ["ho\x00me"], "etymology": "Lat\x00in"})

    assert response.status_code == 200, response.text
    assert (response.json()["defs"], response.json()["etymology"]) == (["home"], "Latin")


async def test_searches_ignore_nul_characters(client):
    await save_word(client, "casa")

    search = await client.post("/words/search", json={"query": "ga\x00to", "language": "es"})
    vocabulary = await client.get("/words/vocabulary", params={"language": "es", "query": "ca\x00s"})

    assert search.status_code == 200, search.text
    assert search.json()["words"], "the mock dictionary has gato"
    assert [item["name"] for item in vocabulary.json()["items"]] == ["casa"]
