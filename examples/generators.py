from core.example_engine import ExampleEngine
from examples.base import ExampleGenerator
from examples.cloudflare import CloudflareExampleGenerator
from examples.mock import MockCloudflareExampleGenerator
from settings import settings


def build_example_generators() -> dict[ExampleEngine, ExampleGenerator]:
    """A generator for every engine, mocked when `use_mocks` is on.

    Every engine gets one, cheap to make (nothing connects until the first
    example): whether an engine is offered is `settings.example_generators`,
    checked by the route. The settings refuse to start with Cloudflare on, real
    APIs and no credentials, so empty ones here only reach the mock.
    """
    account_id = settings.cloudflare_account_id.get_secret_value() if settings.cloudflare_account_id else ""
    api_token = settings.cloudflare_api_token.get_secret_value() if settings.cloudflare_api_token else ""
    cloudflare = MockCloudflareExampleGenerator if settings.use_mocks else CloudflareExampleGenerator
    return {ExampleEngine.CLOUDFLARE: cloudflare(account_id, api_token)}


EXAMPLE_GENERATORS = build_example_generators()
