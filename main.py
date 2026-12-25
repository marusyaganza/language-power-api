import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from audio.router import router as audio_router
from auth.dependencies import limit_requests_per_ip
from auth.router import auth_router
from core.database import engine
from core.media_storage import LOCAL_MEDIA_DIR, STORAGE, LocalFolderStorage
from core.proxy_signature import require_proxy_signature
from core.redis import redis_client
from core.sentry import init_sentry
from examples.router import router as examples_router
from games.router import router as games_router
from games.router import settings_router as game_settings_router
from images.router import router as images_router
from settings import settings
from texts.router import router as texts_router
from words.router import router as words_router

# The app's own log lines go to stderr, which Cloud Run keeps as logs. Without
# this, Python drops everything below WARNING. Warnings only, as for libraries
# (httpx logs every request at INFO), except the audio module's one INFO line
# per generation, kept for comparing engines.
logging.basicConfig(level=logging.WARNING, format="%(levelname)s:     %(name)s: %(message)s")
logging.getLogger("audio").setLevel(logging.INFO)

# Before the app is created, so Sentry's FastAPI integration sees all of it.
init_sentry(settings)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """On shutdown, close the Redis connections and the database pool."""
    yield
    await redis_client.aclose()
    await engine.dispose()


# Shown at the top of /docs and /redoc.
_DESCRIPTION = """\
Backend of [Language Power](https://github.com/marusyaganza/language-power-api), a vocabulary trainer
for English and Spanish, with Korean in beta: dictionary search, a personal vocabulary, and games
scheduled by spaced repetition.

Authentication is a session cookie set by `POST /auth/login` or `POST /auth/signup`. Opened from the
app's own site, "Try it out" uses the session of the app open in the same browser.
"""
_app_info = {"title": "Language Power API", "version": "3.0.0", "description": _DESCRIPTION}

if settings.docs_enabled:
    app = FastAPI(lifespan=lifespan, root_path=settings.root_path, **_app_info)
else:
    app = FastAPI(
        lifespan=lifespan, root_path=settings.root_path, docs_url=None, redoc_url=None, openapi_url=None, **_app_info
    )

# Every API route only answers requests from the frontend's proxy, and only so
# many from one IP. In this order: the IP is only known once the signature is
# checked, and route dependencies (the session lookup) run after these.
_from_proxy = [Depends(require_proxy_signature), Depends(limit_requests_per_ip)]
app.include_router(words_router, dependencies=_from_proxy)
app.include_router(auth_router, dependencies=_from_proxy)
app.include_router(games_router, dependencies=_from_proxy)
app.include_router(game_settings_router, dependencies=_from_proxy)
# Listed in /docs only where audio generation is on: elsewhere every /audio route is a 404.
app.include_router(audio_router, dependencies=_from_proxy, include_in_schema=bool(settings.audio_engines))
# Listed in /docs only where image search is on, the same way.
app.include_router(images_router, dependencies=_from_proxy, include_in_schema=bool(settings.image_search_providers))
# And where example generation is on.
app.include_router(examples_router, dependencies=_from_proxy, include_in_schema=bool(settings.example_generators))
# And where texts are on.
app.include_router(texts_router, dependencies=_from_proxy, include_in_schema=settings.texts_enabled)


@app.get("/health", include_in_schema=False)
async def health():
    """For uptime checks and the deploy smoke test: the process is serving.

    Not behind the proxy signature, and checks nothing else, so it reveals
    nothing and costs no database or Redis calls.
    """
    return {"status": "ok"}


# Local development without a bucket: generated files are written to a local
# folder (core.media_storage) and served from here. Never in production, which
# always has MEDIA_BUCKET when audio is on.
if isinstance(STORAGE, LocalFolderStorage):
    app.mount("/media", StaticFiles(directory=LOCAL_MEDIA_DIR, check_dir=False), name="media")


if settings.cors_origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
