# tests/api/test_translation_settings.py
"""Example translation is off by default, needs an AI engine, and is never on a public deployment."""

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
PRIVATE = {"USE_MOCKS": "false", "SIGNUP_ENABLED": "false"}
SETTINGS_ENV = (
    "EXAMPLE_TRANSLATION",
    *CLOUDFLARE_ON,
    "EXAMPLES_PER_LANGUAGE",
    "DAILY_EXAMPLES_PER_LANGUAGE",
    "AUDIO_ENGINES",
    "IMAGE_SEARCH_PROVIDERS",
    "MEDIA_BUCKET",
    "TEXTS_ENABLED",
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


def deploy_env(name: str) -> dict[str, str]:
    """A deployment's settings, with the secrets Cloud Run passes it."""
    env = yaml.safe_load((DEPLOY / f"{name}.env.yaml").read_text(encoding="utf-8"))
    secrets = ("PIXABAY_API_KEY", "CLOUDFLARE_ACCOUNT_ID", "CLOUDFLARE_API_TOKEN")
    return env | dict.fromkeys(secrets, "from-secret-manager")


def test_off_by_default(monkeypatch):
    assert settings_from(PRIVATE | CLOUDFLARE_ON, monkeypatch).example_translation is False


def test_the_demo_refuses_to_start_with_it(monkeypatch):
    with pytest.raises(ValidationError, match="Example translation is for private deployments only"):
        settings_from(deploy_env("demo") | {"EXAMPLE_TRANSLATION": "true"}, monkeypatch)


def test_the_personal_deployment_starts_with_it(monkeypatch):
    env = deploy_env("personal") | {"EXAMPLE_TRANSLATION": "true"}

    assert settings_from(env, monkeypatch).example_translation is True


@pytest.mark.parametrize("use_mocks", ["true", "false"])
def test_it_refuses_to_start_without_an_engine(monkeypatch, use_mocks):
    env = {"USE_MOCKS": use_mocks, "SIGNUP_ENABLED": "false", "EXAMPLE_TRANSLATION": "true"}

    with pytest.raises(ValidationError, match="EXAMPLE_TRANSLATION needs EXAMPLE_GENERATORS"):
        settings_from(env, monkeypatch)


def test_mocks_start_with_it_and_open_signup(monkeypatch):
    env = {"USE_MOCKS": "true", "SIGNUP_ENABLED": "true", "EXAMPLE_TRANSLATION": "true"} | CLOUDFLARE_ON

    assert settings_from(env, monkeypatch).example_translation is True


async def test_the_config_says_whether_it_is_on(make_client, monkeypatch):
    client = make_client()
    monkeypatch.setattr(settings, "example_translation", True)
    assert (await client.get("/auth/config")).json()["example_translation"] is False  # no engine

    monkeypatch.setattr(settings, "example_generators", ["cloudflare"])

    assert (await client.get("/auth/config")).json()["example_translation"] is True
