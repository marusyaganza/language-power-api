"""Cloudflare Workers AI, through its OpenAI-compatible chat endpoint.

Facts that shape this class (Cloudflare's docs, read 2026-12-15; the notes' example-generation plan):
- On the Workers Free plan, requests past the day's 10,000 free neurons fail with
  429 and code 3036 until 00:00 UTC; 429 with code 3040 means no capacity for now.
- 408 is Cloudflare's own timeout.
- JSON mode doesn't cover Gemma, so the prompt asks for JSON and `examples.prompt` checks it.
- Gemma thinks before answering unless told not to; thinking would use up `max_tokens`.
"""

import logging

import httpx

from core.example_engine import ExampleEngine
from examples.base import (
    ExampleGenerator,
    ExampleGeneratorBusyError,
    ExampleGeneratorError,
    ExampleGeneratorTimeoutError,
    ExampleRefusedError,
)

logger = logging.getLogger(__name__)

MODEL = "@cf/google/gemma-4-26b-a4b-it"
MAX_TOKENS = 150  # for example sentences; other features pass their own
TEMPERATURE = 0.8
REQUEST_TIMEOUT_SECONDS = 10
API_URL = "https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/v1/chat/completions"


class CloudflareExampleGenerator(ExampleGenerator):
    engine = ExampleEngine.CLOUDFLARE

    def __init__(self, account_id: str, api_token: str):
        self._account_id = account_id
        self._api_token = api_token

    async def _complete(
        self, messages: list[dict], *, max_tokens: int | None = None, temperature: float | None = None
    ) -> str:
        data = await self._request(
            {
                "model": MODEL,
                "messages": messages,
                "max_tokens": max_tokens or MAX_TOKENS,
                "temperature": TEMPERATURE if temperature is None else temperature,
                "chat_template_kwargs": {"enable_thinking": False},
            }
        )
        try:
            choice = data["choices"][0]
            content = choice["message"]["content"]
        except (KeyError, IndexError, TypeError):
            raise ExampleGeneratorError("Cloudflare's answer has an unexpected shape") from None
        if choice.get("finish_reason") == "length" or not isinstance(content, str) or not content.strip():
            raise ExampleRefusedError("Cloudflare's answer was cut off or empty")
        return content

    async def _request(self, body: dict) -> dict:
        """Cloudflare's JSON answer to this chat completion request.

        Raises:
            ExampleGeneratorTimeoutError, ExampleGeneratorBusyError, ExampleGeneratorError.
            Messages name only the kind of failure: httpx's own messages include
            the URL, and the URL includes the account id.
        """
        try:
            async with httpx.AsyncClient(timeout=REQUEST_TIMEOUT_SECONDS) as client:
                resp = await client.post(
                    API_URL.format(account_id=self._account_id),
                    json=body,
                    headers={"Authorization": f"Bearer {self._api_token}"},
                )
        except httpx.TimeoutException:
            raise ExampleGeneratorTimeoutError("Cloudflare didn't answer in time") from None
        except httpx.HTTPError as exc:
            raise ExampleGeneratorError(f"Cloudflare request failed: {type(exc).__name__}") from None
        if resp.status_code == 408:
            raise ExampleGeneratorTimeoutError("Cloudflare timed out")
        if resp.status_code == 429:
            codes = _error_codes(resp)
            logger.warning("Cloudflare refused an example request with 429, error codes %s", codes)
            if 3036 in codes:
                raise ExampleGeneratorBusyError("Today's free allowance for examples is used up")
            raise ExampleGeneratorBusyError("Cloudflare is busy")
        if resp.status_code != 200:
            codes = _error_codes(resp)
            logger.warning("Cloudflare answered an example request with %s, error codes %s", resp.status_code, codes)
            raise ExampleGeneratorError(f"Cloudflare answered with status {resp.status_code}")
        try:
            return resp.json()
        except ValueError:
            raise ExampleGeneratorError("Cloudflare's answer isn't JSON") from None


def _error_codes(resp: httpx.Response) -> list[int]:
    """Cloudflare's error codes in a failed answer (only the numbers: messages may echo the request)."""
    try:
        errors = resp.json().get("errors") or []
        return [error["code"] for error in errors if isinstance(error, dict) and isinstance(error.get("code"), int)]
    except (ValueError, AttributeError):
        return []
