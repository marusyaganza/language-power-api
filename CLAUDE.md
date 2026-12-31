# CLAUDE.md

Backend of Language Power, a vocabulary trainer: FastAPI, async SQLAlchemy 2.0 (psycopg 3), PostgreSQL, Redis. The README's "Architecture" section explains the design. This file holds the rules to follow when changing or reviewing code.

## Commands

```bash
docker compose up -d   # PostgreSQL and Redis, needed by the API tests
ruff check .           # lint
ruff format --check .  # formatting (line length 120, pyproject.toml)
python -m pytest -q    # all tests; tests/unit alone needs no database or Redis
```

## Layers

Feature modules are split into these layers. `words`, `games` and `texts` have all three; `auth`, `audio`, `images` and `examples` have a router and a service only; `users` has a service only.

- **Router:** HTTP only. Reads the request, passes the current user to a service, maps the service's domain errors to status codes.
- **Service:** the rules. Raises domain errors that know nothing about HTTP, and owns the transaction: one `await db.commit()` per write.
- **Repository** (`repository.py`): SQLAlchemy 2.0 `select()` queries. Never commits (may flush).

## Rules

- **Another user's data is a 404**, exactly like data that doesn't exist. Every query on user data filters by `user_id`; Redis keys for user data include it (`core/pending_media.py`, game sessions).
- **Relationships are `lazy="raise"`.** Load what a query needs with `selectinload(...)`, built inside the query function, never as a module-level constant (that configures the mappers at import and the app fails to start).
- **Don't `refresh()` after a commit to reload relationships:** it expires them, and the next access raises. Refreshing a new object for its server-set columns is fine.
- **Blocking or CPU-bound work** (bcrypt, Pillow, the Cloud Storage client) runs in `asyncio.to_thread`.
- **Dictionaries:** one provider class per language, even when two languages use the same API. Shared code goes only in an API-family base class (`dictionary/merriam_webster/`). Nothing outside `dictionary/` depends on which provider is in use.
- **Private-deployment features:** audio generation and image search are off by default, and `Settings.media_only_on_private_deployments` refuses to start with them on while signup is open and mocks are off. A new paid or storage-using feature joins that check. Example generation is the exception: allowed on the demo, but `Settings.examples_need_credentials_and_public_limits` refuses to start without its limits while signup is open and mocks are off. The demo offers only the languages its `ENABLED_LANGUAGES` lists; a new language stays off it until added there.
- **Tests never call real APIs.** `tests/conftest.py` forces mocks and stops the run if a real provider is configured. API tests run against real PostgreSQL and Redis, not mocks of them. Test what is likely to break; don't chase coverage.
- **Scripts** (`games/seed.py`, `dictionary/ko/import_krdict.py`) commit on their own; the one-commit-per-write rule is for the API.
- **Model changes come with an Alembic migration.** The API tests run every migration.
- **Diagrams:** the README's Mermaid diagrams (architecture, deployment) are the same in both repos (this one and [language-power-client](https://github.com/marusyaganza/language-power-client)). A change that adds or removes a service, or changes which deployment uses it, updates them in both.
- **Scope:** a change touches only what its task needs. Mention unrelated problems instead of fixing them.

## Reviewing

Check in this order:

1. Ownership and auth: a route or query that can reach another user's data, or a missing `user_id` filter.
2. A demo-reachable path to a private-deployment feature, or a paid API call without a limit.
3. Relationships accessed without being loaded (an error at runtime, not in the editor).
4. Commits outside the service, or more than one per write.
5. Everything else: bugs, missing tests for logic likely to break, unclear names.

Skip formatting and style that ruff already enforces.
