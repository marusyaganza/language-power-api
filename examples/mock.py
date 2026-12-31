"""An example generator that makes up Cloudflare's answers instead of calling it.

Used when the `use_mocks` setting is on (see `examples.generators`): in tests
and local development. Only the HTTP request is replaced, so the prompt, the
retry and the checks on the answer are the real ones.

The sentence names the word and how many examples it already has, so each
click gives another one. Words in `REFUSED` get an answer without JSON, as a
model refusing would give (the route then says it couldn't write one).

A word form comes from `WORD_FORMS` for the selections in it, and is made up
from the selection for others, so any text works in local development. With a
rejected definition, the definition says so. `UNFILLABLE` gets a refusal.

A translation comes from `TRANSLATIONS` for the examples in it, and is made up
for others. With a rejected translation, the translation says so. Words in
`REFUSED` get a refusal here too.
"""

import json

from examples.cloudflare import CloudflareExampleGenerator

REFUSED = frozenset({"unwritable", "인쇄불가"})

UNFILLABLE = "unfillable"

WORD_FORMS = {
    "beat the case": {
        "name": "beat the case",
        "fl": "idiom",
        "definition": "to be found not guilty, or have a charge dropped (slang)",
        "translation": None,
    },
    "día de perros": {
        "name": "día de perros",
        "fl": "idiom",
        "definition": "a miserable day, with awful weather or bad luck (informal)",
        "translation": "What a lousy day.",
    },
    "진땀을 뺐어요": {
        "name": "진땀을 빼다",
        "fl": "idiom",
        "definition": "to have a very hard time with something, to sweat it",
        "translation": "I really sweated over it.",
    },
    "ole": {"name": "ole", "fl": "adjective", "definition": "old (informal)", "translation": None},
}

TRANSLATIONS = {
    "Nos sentamos en un banco del parque.": "We sat on a park bench.",
    "차 한잔 하실래요?": "Would you like a cup of tea?",
}

SENTENCES = {
    "English": ("This is example {n} for {word}.", None),
    "Spanish": ("Este es el ejemplo {n} de {word}.", "This is example {n} for {word}."),
    "Korean": ("{word}의 예문 {n}번이에요.", "This is example {n} for {word}."),
}


class MockCloudflareExampleGenerator(CloudflareExampleGenerator):
    def __init__(self, account_id: str = "", api_token: str = ""):
        super().__init__(account_id, api_token)
        self.requests: list[dict] = []  # what reached "Cloudflare", for tests

    async def _request(self, body: dict) -> dict:
        self.requests.append(body)
        entry = json.loads(body["messages"][-1]["content"])
        if "selection" in entry:
            content = _word_form(entry)
        elif entry["word"] in REFUSED:
            content = "I can't help with that."
        elif "definitions" in entry:
            content = _translation(entry)
        else:
            text, translation = SENTENCES[entry["language"]]
            n = len(entry.get("existing_examples", [])) + 1
            fill = {"n": n, "word": entry["word"]}
            answer = {"text": text.format(**fill), "translation": translation and translation.format(**fill)}
            content = json.dumps(answer, ensure_ascii=False)
        return {"choices": [{"message": {"role": "assistant", "content": content}, "finish_reason": "stop"}]}


def _word_form(entry: dict) -> str:
    selection = entry["selection"]
    if selection == UNFILLABLE:
        return "I can't help with that."
    form = WORD_FORMS.get(selection) or {
        "name": selection,
        "fl": "phrase" if " " in selection else "other",
        "definition": "what it means in this sentence (mock)",  # no selection: Korean would fail the check
        "translation": None if entry["language"] == "English" else "The sentence in English (mock).",
    }
    if "rejected_definition" in entry:
        form = {**form, "definition": "another meaning in this sentence (mock)"}
    return json.dumps(form, ensure_ascii=False)


def _translation(entry: dict) -> str:
    translation = TRANSLATIONS.get(entry["sentence"], "The example in English (mock).")
    if "rejected_translation" in entry:
        translation = "Another translation of the example (mock)."
    return json.dumps({"translation": translation})
