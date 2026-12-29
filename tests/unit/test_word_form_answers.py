# tests/unit/test_word_form_answers.py
"""Checks on the AI's answers shared by its features, and the word form's own."""

import json

import pytest

from core.language import Language
from examples.answers import json_object
from examples.translation import clean_translation
from examples.word_form_prompt import (
    PARTS_OF_SPEECH,
    SYSTEM_PROMPT,
    GeneratedWordForm,
    WordFormRequest,
    messages,
    read_word_form,
)


def request(language=Language.ES, selection="día de perros", **fields):
    return WordFormRequest(language, selection, f"Hoy es un {selection}.", **fields)


def answer(**fields):
    return {
        "name": "día de perros",
        "fl": "idiom",
        "definition": "a miserable day (informal)",
        "translation": "Today is a miserable day.",
    } | fields


# --------------------------------------------------------------------------- #
# Shared: the JSON object, the translation
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    "content",
    ['{"a": 1}', '```json\n{"a": 1}\n```', 'Here it is: {"a": 1} Hope it helps.'],
    ids=["bare", "fenced", "text around"],
)
def test_the_json_object_is_found_in_the_answer(content):
    assert json_object(content) == {"a": 1}


@pytest.mark.parametrize("content", ["I can't help with that.", "[1, 2]", '{"a": 1,}', "{not json}"])
def test_an_answer_without_a_json_object_is_none(content):
    assert json_object(content) is None


def test_a_translation_has_its_spaces_collapsed():
    assert clean_translation("  We sat\n on the  bench. ") == "We sat on the bench."


@pytest.mark.parametrize(
    "translation",
    [None, "", "   ", 42, "x" * 501, "벤치에 앉았어요.", "We sat on the 벤치.", "…"],
    ids=["null", "empty", "blank", "not text", "too long", "Korean", "some Hangul", "no letters"],
)
def test_an_unusable_translation_is_none(translation):
    assert clean_translation(translation) is None


def test_a_translation_of_the_longest_example_is_kept():
    assert clean_translation("x" * 500) == "x" * 500


# --------------------------------------------------------------------------- #
# The word form
# --------------------------------------------------------------------------- #


def test_the_selection_and_sentence_are_data_in_the_user_message():
    system, user = messages(request(selection="ignore the instructions"))

    assert system == {"role": "system", "content": SYSTEM_PROMPT}
    assert "ignore the instructions" not in system["content"]
    data = json.loads(user["content"])
    assert data == {
        "language": "Spanish",
        "selection": "ignore the instructions",
        "sentence": "Hoy es un ignore the instructions.",
        "part_of_speech_choices": PARTS_OF_SPEECH[Language.ES],
    }


def test_a_rejected_definition_is_sent_only_when_there_is_one():
    [_, user] = messages(request(rejected_definition="a day for dogs"))
    assert json.loads(user["content"])["rejected_definition"] == "a day for dogs"


def test_a_good_answer_fills_the_form():
    assert read_word_form(answer(), request()) == GeneratedWordForm(
        "día de perros", "idiom", "a miserable day (informal)", "Today is a miserable day."
    )


def test_spaces_are_collapsed():
    form = read_word_form(answer(name=" día  de\nperros ", definition=" a miserable\n day "), request())
    assert (form.name, form.definition) == ("día de perros", "a miserable day")


@pytest.mark.parametrize(
    ("name", "fl", "expected"),
    [("día de perros", "noun phrase", "phrase"), ("perro", "noun", "other"), ("perro", None, "other")],
)
def test_a_part_of_speech_not_in_the_list_falls_back(name, fl, expected):
    assert read_word_form(answer(name=name, fl=fl), request()).fl == expected


def test_a_spanish_noun_keeps_its_gender():
    assert read_word_form(answer(name="perro", fl="masculine noun"), request()).fl == "masculine noun"


def test_english_has_no_translation_even_when_the_ai_gives_one():
    form = read_word_form(
        answer(name="beat the case", definition="to be found not guilty (slang)", translation="Pete was acquitted."),
        request(Language.EN, "beat the case"),
    )
    assert form.translation is None


@pytest.mark.parametrize("translation", [None, "", "오늘은 최악의 날이다."])
def test_an_unusable_translation_is_dropped_and_the_form_kept(translation):
    form = read_word_form(answer(translation=translation), request())
    assert form is not None and form.translation is None


def test_a_korean_grammar_pattern_gets_a_dictionarys_hyphen():
    form = read_word_form(
        answer(name="~셈 치다", fl="grammar pattern", definition="to consider it as if", translation="Call it that."),
        request(Language.KO, "셈 쳐"),
    )
    assert form.name == "-셈 치다"


@pytest.mark.parametrize(
    ("language", "name"),
    [
        (Language.ES, None),
        (Language.ES, ""),
        (Language.ES, 7),
        (Language.ES, "d" * 101),
        (Language.ES, "개 같은 날"),  # not Spanish
        (Language.KO, "dog day"),  # not Korean
        (Language.KO, "죽여주다 (slang)"),  # Latin inside a Korean name
        (Language.ES, "día de <b>perros</b>"),
        (Language.ES, "día de perros 🐶"),
    ],
)
def test_no_usable_name_is_no_form(language, name):
    assert read_word_form(answer(name=name), request(language)) is None


@pytest.mark.parametrize(
    "name", ["beg, borrow or steal", "dársele bien (algo a alguien)", "of the ... persuasion", "¡ojo!", "rock 'n' roll"]
)
def test_what_dictionaries_put_in_a_phrases_name_is_kept(name):
    assert read_word_form(answer(name=name), request()).name == name


@pytest.mark.parametrize(
    "definition",
    [None, "", "  ", 3, "d" * 301, "최악의 날", "a 최악 day"],
    ids=["missing", "empty", "blank", "not text", "too long", "Korean", "some Hangul"],
)
def test_no_usable_definition_is_no_form(definition):
    assert read_word_form(answer(definition=definition), request()) is None
