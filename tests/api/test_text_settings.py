# tests/api/test_text_settings.py
"""Texts are off by default, and never on a public deployment."""

from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from settings import Settings, settings

pytestmark = pytest.mark.anyio

DEPLOY = Path(__file__).resolve().parents[2] / "deploy"
SETTINGS_ENV = ("TEXTS_ENABLED", "SIGNUP_ENABLED", "USE_MOCKS", "AUDIO_ENGINES", "IMAGE_SEARCH_PROVIDERS")


def settings_from(env: dict[str, str], monkeypatch) -> Settings:
    """Settings built from these env vars only (no `.env` file), as Cloud Run would."""
    for name in SETTINGS_ENV:
        monkeypatch.delenv(name, raising=False)
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    return Settings(_env_file=None)


def test_off_by_default(monkeypatch):
    assert settings_from({"USE_MOCKS": "false", "SIGNUP_ENABLED": "false"}, monkeypatch).texts_enabled is False


def test_the_demo_refuses_to_start_with_texts(monkeypatch):
    demo = yaml.safe_load((DEPLOY / "demo.env.yaml").read_text(encoding="utf-8"))

    with pytest.raises(ValidationError, match="Texts are for private deployments only"):
        settings_from(demo | {"TEXTS_ENABLED": "true"}, monkeypatch)


def test_a_private_deployment_starts_with_texts(monkeypatch):
    env = {"USE_MOCKS": "false", "SIGNUP_ENABLED": "false", "TEXTS_ENABLED": "true"}

    assert settings_from(env, monkeypatch).texts_enabled is True


def test_the_personal_deployment_starts_with_texts_on_as_it_is(monkeypatch):
    """With its other features' secrets, as Cloud Run passes them."""
    env = yaml.safe_load((DEPLOY / "personal.env.yaml").read_text(encoding="utf-8")) | {
        "PIXABAY_API_KEY": "from-secret-manager",
        "CLOUDFLARE_ACCOUNT_ID": "from-secret-manager",
        "CLOUDFLARE_API_TOKEN": "from-secret-manager",
    }

    assert settings_from(env, monkeypatch).texts_enabled is True


def test_mocks_start_with_texts_and_open_signup(monkeypatch):
    env = {"USE_MOCKS": "true", "SIGNUP_ENABLED": "true", "TEXTS_ENABLED": "true"}

    assert settings_from(env, monkeypatch).texts_enabled is True


async def test_the_config_says_whether_texts_are_on(make_client, monkeypatch):
    client = make_client()
    assert (await client.get("/auth/config")).json()["texts"] is False

    monkeypatch.setattr(settings, "texts_enabled", True)

    assert (await client.get("/auth/config")).json()["texts"] is True
