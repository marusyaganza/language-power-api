"""An example generator that makes up Cloudflare's answers instead of calling it.

Used when the `use_mocks` setting is on (see `examples.generators`): in tests
and local development. Only the HTTP request is replaced, so the prompt, the
retry and the checks on the answer are the real ones.

The sentence names the word and how many examples it already has, so each
click gives another one. Words in `REFUSED` get an answer without JSON, as a
model refusing would give (the route then says it couldn't write one).
"""

import json

from examples.cloudflare import CloudflareExampleGenerator

REFUSED = frozenset({"unwritable", "인쇄불가"})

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
        if entry["word"] in REFUSED:
            content = "I can't help with that."
        else:
            text, translation = SENTENCES[entry["language"]]
            n = len(entry.get("existing_examples", [])) + 1
            fill = {"n": n, "word": entry["word"]}
            answer = {"text": text.format(**fill), "translation": translation and translation.format(**fill)}
            content = json.dumps(answer, ensure_ascii=False)
        return {"choices": [{"message": {"role": "assistant", "content": content}, "finish_reason": "stop"}]}
