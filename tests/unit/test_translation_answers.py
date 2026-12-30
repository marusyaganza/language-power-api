# tests/unit/test_translation_answers.py
"""The translate button's prompt: what's sent, capped, and what's read back."""

import json

from core.language import Language
from examples import word_form_prompt
from examples.translation import TRANSLATION_RULES
from examples.translation_prompt import (
    MAX_DEFINITION_LENGTH,
    MAX_DEFINITIONS,
    MAX_INPUT_LENGTH,
    SYSTEM_PROMPT,
    TranslationRequest,
    messages,
    read_translation,
)


def request(**fields):
    values = {
        "name": "banco",
        "language": Language.ES,
        "fl": "noun",
        "definitions": ["bank", "bench"],
        "text": "Nos sentamos en un banco.",
    }
    return TranslationRequest(**(values | fields))


def sent(req: TranslationRequest) -> dict:
    system, user = messages(req)
    assert system == {"role": "system", "content": SYSTEM_PROMPT}
    return json.loads(user["content"])


def test_the_word_its_definitions_and_the_example_are_sent_as_data():
    assert sent(request()) == {
        "word": "banco",
        "language": "Spanish",
        "part_of_speech": "noun",
        "definitions": ["bank", "bench"],
        "sentence": "Nos sentamos en un banco.",
    }


def test_user_text_is_capped():
    data = sent(
        request(
            definitions=[" ", *(f"sense {n} " + "x" * 400 for n in range(7))],
            text="palabra " * 100,
            rejected="  a   bench " + "y" * 600,
        )
    )

    assert len(data["definitions"]) == MAX_DEFINITIONS
    assert data["definitions"][0].startswith("sense 0")  # the blank one is left out
    assert all(len(d) == MAX_DEFINITION_LENGTH for d in data["definitions"])
    assert len(data["sentence"]) <= MAX_INPUT_LENGTH
    assert data["rejected_translation"].startswith("a bench")
    assert len(data["rejected_translation"]) == MAX_INPUT_LENGTH


def test_a_rejected_translation_is_sent_only_when_there_is_one():
    assert "rejected_translation" not in sent(request(rejected="  "))
    assert sent(request(rejected="We sat on a bench."))["rejected_translation"] == "We sat on a bench."


def test_korean_is_named_as_such():
    korean = request(name="차", language=Language.KO, definitions=["car"], text="차 한잔 하실래요?")
    assert sent(korean)["language"] == "Korean"


def test_the_translation_is_read_and_checked():
    assert read_translation({"translation": " We sat   on a bench. "}) == "We sat on a bench."
    assert read_translation({"translation": "벤치에 앉았어요."}) is None
    assert read_translation({"translation": None}) is None
    assert read_translation({}) is None


def test_both_prompts_share_the_rules_and_say_how_to_translate_the_word():
    assert TRANSLATION_RULES in SYSTEM_PROMPT
    assert "The sentence decides" in SYSTEM_PROMPT
    assert TRANSLATION_RULES in word_form_prompt.SYSTEM_PROMPT
    assert "in the sense of your definition" in word_form_prompt.SYSTEM_PROMPT
