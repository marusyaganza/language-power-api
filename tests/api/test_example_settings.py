# tests/api/test_example_settings.py
"""Example generation is off by default, and needs its limits on the public demo."""

from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from settings import Settings, settings

pytestmark = pytest.mark.anyio

DEPLOY = Path(__file__).resolve().parents[2] / "deploy"
CLOUDFLARE_ON = {
    "EXAMPLE_GENERATORS": '["cloudflare"]',
    "CLOUDFLARE_ACCOUNT_ID": "some-account",
    "CLOUDFLARE_API_TOKEN": "some-token",
}
LIMITS = {"EXAMPLES_PER_LANGUAGE": "10", "DAILY_EXAMPLES_PER_LANGUAGE": "250"}
PRIVATE = {"USE_MOCKS": "false", "SIGNUP_ENABLED": "false"}
SETTINGS_ENV = (
    *CLOUDFLARE_ON,
    *LIMITS,
    "AUDIO_ENGINES",
    "IMAGE_SEARCH_PROVIDERS",
    "MEDIA_BUCKET",
    "SIGNUP_ENABLED",
    "USE_MOCKS",
)


def settings_from(env: dict[str, str], monkeypatch) -> Settings:
    """Settings built from these env vars only (no `.env` file), as Cloud Run would."""
    for name in SETTINGS_ENV:
        monkeypatch.delenv(name, raising=False)
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    return Settings(_env_file=None)


def demo_env() -> dict[str, str]:
    """The demo's settings without its example limits, so each test sets its own."""
    env = yaml.safe_load((DEPLOY / "demo.env.yaml").read_text(encoding="utf-8"))
    return {name: value for name, value in env.items() if name not in LIMITS}


@pytest.mark.parametrize("env", [{}, {"EXAMPLE_GENERATORS": ""}, {"EXAMPLE_GENERATORS": "[]"}])
def test_unset_or_empty_means_off(monkeypatch, env):
    assert settings_from(PRIVATE | env, monkeypatch).example_generators == []


def test_an_unknown_engine_is_rejected(monkeypatch):
    with pytest.raises(ValidationError):
        settings_from({"USE_MOCKS": "true", "EXAMPLE_GENERATORS": '["unknown"]'}, monkeypatch)


@pytest.mark.parametrize("missing", LIMITS)
def test_the_demo_refuses_to_start_without_both_limits(monkeypatch, missing):
    limits = {name: value for name, value in LIMITS.items() if name != missing}

    with pytest.raises(ValidationError, match=f"error, {missing} must be set"):
        settings_from(demo_env() | CLOUDFLARE_ON | limits, monkeypatch)


def test_the_demo_starts_with_both_limits(monkeypatch):
    built = settings_from(demo_env() | CLOUDFLARE_ON | LIMITS, monkeypatch)

    assert built.example_generators == ["cloudflare"]
    assert (built.examples_per_language, built.daily_examples_per_language) == (10, 250)


def test_a_private_deployment_needs_no_limits(monkeypatch):
    assert settings_from(PRIVATE | CLOUDFLARE_ON, monkeypatch).examples_per_language is None


@pytest.mark.parametrize("name", ["CLOUDFLARE_ACCOUNT_ID", "CLOUDFLARE_API_TOKEN"])
@pytest.mark.parametrize("value", [None, "", "  "], ids=["unset", "empty", "blank"])
def test_cloudflare_needs_its_credentials(monkeypatch, name, value):
    env = PRIVATE | CLOUDFLARE_ON
    del env[name]
    if value is not None:
        env[name] = value

    with pytest.raises(ValidationError, match=f"error, {name} must be set"):
        settings_from(env, monkeypatch)


def test_a_refusal_to_start_doesnt_print_the_settings(monkeypatch):
    """Pydantic prints part of the input by default, and which keys end up in it depends on their order."""
    with pytest.raises(ValidationError) as error:
        settings_from(demo_env() | CLOUDFLARE_ON, monkeypatch)

    assert "input_value" not in str(error.value)


def test_mocks_need_no_credentials_and_no_limits(monkeypatch):
    env = {"USE_MOCKS": "true", "SIGNUP_ENABLED": "true", "EXAMPLE_GENERATORS": '["cloudflare"]'}

    assert settings_from(env, monkeypatch).example_generators == ["cloudflare"]


async def test_the_config_says_whether_example_generation_is_on_and_its_limit(make_client, monkeypatch):
    client = make_client()
    config = (await client.get("/auth/config")).json()
    assert (config["example_generation"], config["examples_per_language"]) == (False, None)

    monkeypatch.setattr(settings, "example_generators", ["cloudflare"])
    monkeypatch.setattr(settings, "examples_per_language", 10)

    config = (await client.get("/auth/config")).json()
    assert (config["example_generation"], config["examples_per_language"]) == (True, 10)
