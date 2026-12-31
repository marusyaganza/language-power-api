import json
from typing import Annotated, Self

from pydantic import Field, PositiveInt, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

from core.audio_engine import AudioEngine
from core.example_engine import ExampleEngine
from core.image_source import ImageSource
from core.language import Language


class Settings(BaseSettings):
    # True: dictionary lookups read made-up responses (dictionary/fixtures)
    # and need no keys. False: they call Merriam-Webster with the keys below.
    use_mocks: bool = False
    english_api_key: SecretStr | None = None
    spanish_api_key: SecretStr | None = None

    # The languages this deployment offers, as JSON in the environment:
    # ENABLED_LANGUAGES='["en", "es"]'. Requests in any other language are
    # rejected, and /auth/config tells the frontend which to show. Every
    # language by default; the demo lists its languages, so a new one
    # reaches it only when added there.
    enabled_languages: list[Language] = Field(default_factory=lambda: list(Language), min_length=1)

    database_url: str = "postgresql+psycopg://app_user:dev_password@localhost:5432/language_app"
    signup_enabled: bool = True

    # rediss://user:password@host:port for TLS with a password (Upstash);
    # the trailing number is the Redis database.
    redis_url: str = "redis://localhost:6379/0"

    session_cookie_name: str = "session_id"
    session_ttl_seconds: int = 60 * 60 * 24 * 30  # 30 days
    cookie_secure: bool = False  # True in production: the cookie only travels over HTTPS

    # /docs, /redoc and /openapi.json. Off in production.
    docs_enabled: bool = True
    # The prefix the browser uses for the API when a proxy strips it before
    # forwarding: "/api" behind Netlify. Then /docs loads /api/openapi.json and
    # "Try it out" goes through the proxy. Routes match with or without the
    # prefix, so direct calls (the uptime check's /health) still work.
    root_path: str = Field(default="", pattern=r"^(/[^/]+)*$")
    # Browser origins allowed to call the API from another site, as JSON in the
    # environment: CORS_ORIGINS='["https://example.com"]'. Empty in production,
    # where the frontend reaches the API through its own proxy (same origin),
    # and then no CORS middleware is installed.
    cors_origins: list[str] = ["http://localhost:5173"]
    # Secret shared with the Netlify proxy, which signs every request it
    # forwards (core.proxy_signature). Unset: requests aren't checked.
    proxy_signature_secret: SecretStr | None = None

    # Rate limits, counted in memory (auth.rate_limit). Every login attempt
    # counts, per email; a successful login starts the count over.
    login_attempt_limit: int = 5
    login_attempt_window_seconds: int = 15 * 60
    # All signups together, from anyone: only matters where signup is open.
    signup_limit: int = 30
    signup_window_seconds: int = 60 * 60
    # Per client IP, where the IP is known: behind the signed Netlify proxy
    # (core.proxy_signature.client_ip), not locally. Logins are then counted
    # per IP and email instead of per email, plus all of an IP's logins
    # together. Signups and logins use the windows above.
    signup_ip_limit: int = 5
    login_ip_limit: int = 30
    # Every request behind the proxy signature, checked before the session
    # lookup, so a script can't use up the Redis command quota.
    request_ip_limit: int = 300
    request_ip_window_seconds: int = 5 * 60

    # Limits for a public deployment, where strangers sign up. Unset (the
    # default) turns each one off. Days are UTC days.
    # Dictionary searches per language: per account, and per day for everyone
    # together (Merriam-Webster's free plan allows 1,000 a day per dictionary).
    searches_per_language: PositiveInt | None = None
    daily_searches_per_language: PositiveInt | None = None
    # New accounts per day.
    daily_signup_limit: PositiveInt | None = None
    # Accounts older than this are logged out, and deleted at the next signup.
    account_ttl_hours: PositiveInt | None = None
    # Saved words per account.
    max_words_per_user: PositiveInt | None = None

    # Audio generation, for private deployments only (see the check below).
    # The engines offered, as JSON in the environment: AUDIO_ENGINES='["google"]'.
    # Empty (the default) turns the feature off, and /auth/config tells the
    # frontend which to show. `AUDIO_ENGINES=` with no value also means off
    # (NoDecode: read as text, then parsed below, so it isn't invalid JSON).
    audio_engines: Annotated[list[AudioEngine], NoDecode] = []
    # Image search for a word's image, for private deployments only too.
    # The sources offered, as JSON: IMAGE_SEARCH_PROVIDERS='["pixabay"]'.
    # Empty (the default) turns the feature off, the same way as audio.
    image_search_providers: Annotated[list[ImageSource], NoDecode] = []
    pixabay_api_key: SecretStr | None = None
    # Only images suitable for all ages. The personal deployment turns it off.
    image_safe_search: bool = True
    # The Cloud Storage bucket generated audio and picked images are uploaded to (public read).
    media_bucket: str | None = None

    # Example sentences written by AI. Allowed on a public deployment, but only
    # with both limits below set (see the check below).
    # The engines offered, as JSON: EXAMPLE_GENERATORS='["cloudflare"]'.
    # Empty (the default) turns the feature off, the same way as audio.
    example_generators: Annotated[list[ExampleEngine], NoDecode] = []
    cloudflare_account_id: SecretStr | None = None
    cloudflare_api_token: SecretStr | None = None
    # Generated examples per language: per account, and per UTC day for everyone
    # together (Cloudflare's free allowance is shared by all deployments).
    examples_per_language: PositiveInt | None = None
    daily_examples_per_language: PositiveInt | None = None
    # Per account, against repeated clicks.
    example_requests_per_minute: PositiveInt | None = None
    # Translating an example into English with AI, on the same engine as
    # example generation (it needs EXAMPLE_GENERATORS), for private deployments
    # only (see the check below). Off: its route answers 404.
    example_translation: bool = False

    # Texts to read and learn words from, for private deployments only (see the
    # check below): they hold song lyrics and subtitles, fine for one person's
    # study but not to offer strangers. Off: the /texts routes answer 404.
    texts_enabled: bool = False

    # Error reporting (core.sentry). No DSN: nothing is sent.
    sentry_dsn: SecretStr | None = None
    sentry_environment: str = "local"  # "demo" on the demo, the only deployment with a DSN
    # The commit the image was built from; the Dockerfile sets it from GIT_SHA.
    sentry_release: str | None = None

    # A failed check would otherwise print the raw input, keys included, to the logs.
    model_config = SettingsConfigDict(env_file=".env", hide_input_in_errors=True)

    @model_validator(mode="after")
    def keys_required_without_mocks(self) -> Self:
        missing = [name.upper() for name in ("english_api_key", "spanish_api_key") if getattr(self, name) is None]
        if not self.use_mocks and missing:
            raise ValueError(f"{', '.join(missing)} must be set when USE_MOCKS is off")
        return self

    @field_validator("audio_engines", "image_search_providers", "example_generators", mode="before")
    @classmethod
    def feature_list_from_text(cls, value):
        """The environment's text: JSON, or nothing at all for "off"."""
        if isinstance(value, str):
            return json.loads(value) if value.strip() else []
        return value

    def media_features_on(self) -> list[str]:
        """The settings of the media features that are turned on, by name."""
        features = {"AUDIO_ENGINES": self.audio_engines, "IMAGE_SEARCH_PROVIDERS": self.image_search_providers}
        return [name for name, value in features.items() if value]

    @model_validator(mode="after")
    def media_only_on_private_deployments(self) -> Self:
        """Refuse to start with audio generation or image search on a public deployment.

        Every saved file uses one of the bucket's free writes, generations cost
        money, and nothing limits strangers' use of them. Open signup with real
        APIs is the public demo; with mocks (tests, local development) nothing
        is paid for.
        """
        features = self.media_features_on()
        if not features or self.use_mocks:
            return self
        names = " and ".join(features)
        if self.signup_enabled:
            raise ValueError(f"Media features are for private deployments only: turn off {names} or SIGNUP_ENABLED")
        if not self.media_bucket:
            raise ValueError(f"MEDIA_BUCKET must be set when {names} is on and USE_MOCKS is off")
        pixabay_key = self.pixabay_api_key.get_secret_value() if self.pixabay_api_key else ""
        if ImageSource.PIXABAY in self.image_search_providers and not pixabay_key.strip():
            raise ValueError("PIXABAY_API_KEY must be set when IMAGE_SEARCH_PROVIDERS has pixabay and USE_MOCKS is off")
        return self

    @model_validator(mode="after")
    def texts_only_on_private_deployments(self) -> Self:
        """Refuse to start with texts on a public deployment.

        The same rule as the media features, without their bucket: open signup
        with real APIs is the public demo, where strangers would store copyrighted
        texts. With mocks (tests, local development) nobody else uses the app.
        """
        if self.texts_enabled and self.signup_enabled and not self.use_mocks:
            raise ValueError("Texts are for private deployments only: turn off TEXTS_ENABLED or SIGNUP_ENABLED")
        return self

    @model_validator(mode="after")
    def translation_only_on_private_deployments(self) -> Self:
        """Refuse to start with example translation on a public deployment, or without an engine.

        It has no limits: it's for one person's study, where Cloudflare's free
        allowance is enough. Open signup with real APIs is the public demo; with
        mocks (tests, local development) nobody else uses the app.
        """
        if not self.example_translation:
            return self
        if not self.example_generators:
            raise ValueError("EXAMPLE_TRANSLATION needs EXAMPLE_GENERATORS: it uses the same AI engine")
        if self.signup_enabled and not self.use_mocks:
            raise ValueError(
                "Example translation is for private deployments only: turn off EXAMPLE_TRANSLATION or SIGNUP_ENABLED"
            )
        return self

    @model_validator(mode="after")
    def examples_need_credentials_and_public_limits(self) -> Self:
        """Refuse to start with example generation on but unable to work, or unlimited for strangers.

        Unlike the media features it may run on a public deployment: it stores
        nothing and Cloudflare's free plan stops instead of billing. Without
        limits, though, strangers could use up the whole day's allowance.
        """
        if not self.example_generators or self.use_mocks:
            return self
        if ExampleEngine.CLOUDFLARE in self.example_generators:
            credentials = {
                "CLOUDFLARE_ACCOUNT_ID": self.cloudflare_account_id,
                "CLOUDFLARE_API_TOKEN": self.cloudflare_api_token,
            }
            missing = [name for name, value in credentials.items() if not value or not value.get_secret_value().strip()]
            if missing:
                raise ValueError(
                    f"{' and '.join(missing)} must be set when EXAMPLE_GENERATORS has cloudflare and USE_MOCKS is off"
                )
        limits = {
            "EXAMPLES_PER_LANGUAGE": self.examples_per_language,
            "DAILY_EXAMPLES_PER_LANGUAGE": self.daily_examples_per_language,
        }
        unset = [name for name, value in limits.items() if value is None]
        if self.signup_enabled and unset:
            raise ValueError(f"{' and '.join(unset)} must be set when EXAMPLE_GENERATORS and SIGNUP_ENABLED are on")
        return self


settings = Settings()  # automatically loads and validates from .env
