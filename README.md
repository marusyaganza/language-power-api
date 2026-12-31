# Language Power API

[![CI](https://github.com/marusyaganza/language-power-api/actions/workflows/ci.yml/badge.svg)](https://github.com/marusyaganza/language-power-api/actions/workflows/ci.yml)

Language Power is a spaced-repetition language-learning app: a FastAPI, PostgreSQL and Redis backend (this repo) with a [React + TypeScript client](https://github.com/marusyaganza/language-power-client).

Third version of the Language Power application: a vocabulary trainer for English and Spanish, with Korean in beta. This repository is its backend, a FastAPI service with PostgreSQL, Redis and session-based authentication. Users look up words in Merriam-Webster dictionaries (and, for Korean, in a learners' dictionary imported into PostgreSQL), save them to a personal vocabulary, and practise them in games timed by a custom spaced-repetition scheduler. I built both halves: this API and the React + TypeScript frontend, which lives in a [separate repository](https://github.com/marusyaganza/language-power-client).

**Live demo: [language-power.netlify.app](https://language-power.netlify.app/)**. Sign up with any email address; demo accounts are deleted after 24 hours. See [Demo](#demo) for the limits.

## Highlights

- **Live and in use:** a [public demo](#demo) with per-account and daily limits, and a private deployment I use every day.
- **Layered async architecture** with written rules: routers, services that own the transaction, and repositories that build the queries. See [Architecture](#architecture).
- **Session authentication** in Redis, with rate limits per IP and per account, behind a proxy that signs every request.
- **Tested against real services:** API tests run on PostgreSQL and Redis, and every migration runs in CI, next to ruff and a dependency audit.
- **One image, two deployments** on Google Cloud Run, deployed from GitHub Actions through Workload Identity Federation, with no stored service account key.

## Status

- In active development
- Deployed privately for my own daily use, with signup closed
- In beta: Korean and AI example sentences, on both deployments; audio generation and image search, which are still experimental, on the private deployment only
- Also on the private deployment only: texts to read and learn words from, and AI translation of examples
- Public demo: [language-power.netlify.app](https://language-power.netlify.app/); see [Demo](#demo)
- Not a public production service

## Demo

The demo is a separate deployment of the same code, open to anyone who signs up. It looks words up in the live Merriam-Webster API, under limits that keep it within the API's free plan (at most 1,000 queries a day per dictionary) and keep strangers' data short-lived:

- 10 dictionary searches per language for each account, and a daily cap for everyone together
- 10 AI example sentences (beta) per language for each account, at most 5 a minute, and a daily cap for everyone together
- accounts, with everything in them, are deleted after 24 hours
- up to 50 new accounts a day, and 100 saved words per account

The app shows how many searches and AI examples are left, and explains the limits when one is reached. AI examples are in beta: the model can write an odd or wrong sentence, so each one lands in the form to check and edit before saving. Saved words and games keep working after the searches are used up. The demo has English, Spanish and Korean (beta); Korean searches count against the same limits.

- App: [language-power.netlify.app](https://language-power.netlify.app/). Sign up with any email address; it's never contacted.
- API documentation: [language-power.netlify.app/api/docs](https://language-power.netlify.app/api/docs). "Try it out" works with the session of the app open in the same browser.

## Features

- Search English and Spanish words in Merriam-Webster dictionaries, with spelling suggestions when nothing matches
- Korean (beta): search the Korean Learners' Dictionary, imported into PostgreSQL, with English meanings for words, phrases, idioms, proverbs and grammar patterns, found by their other forms too, and suggestions that tolerate a one-letter typo in Hangul
- Save words to a personal vocabulary with their definitions, examples, pronunciation audio, illustrations and, for Spanish nouns, grammatical gender
- Keep your own notes on each word, next to its etymology: Merriam-Webster's for English words, and for Korean ones the Chinese characters or foreign word they come from
- Edit saved words, and browse the vocabulary with search, sorting and pagination
- Practise saved words in six games: pick the meaning, pick the word, type the word, listen and type, name the picture, and noun gender (Spanish only)
- Spaced-repetition scheduling per word and per game, with three presets or custom settings
- Audio generation (beta, private deployment only): generate a saved word's pronunciation with Google Cloud Text-to-Speech, listen to it, try other voices, and keep it by saving the word
- Image search (beta, private deployment only): search Pixabay for a picture of a saved word, starting from its English meaning, and keep one by saving the word
- AI example sentences (beta): write an example for one definition of a word with Cloudflare Workers AI, with an English translation for Spanish and Korean, and edit it before saving; each click gives a different one. Allowed on a public deployment, but only with per-account and daily limits
- AI translation of examples (private deployment only): translate a Spanish or Korean example into English, and check it before saving
- Texts (private deployment only): save subtitles, lyrics or a dialogue to read and learn words from, with a word form filled by AI from a phrase in the text

The custom spaced-repetition scheduler is a simplified one, inspired by Anki's learning steps and intervals, not a reproduction of its algorithm. The games, their rules and the scheduling are described in [docs/games.md](docs/games.md).

## Architecture

```mermaid
flowchart LR
  accTitle: Architecture
  accDescr: A React client calls the FastAPI app over HTTPS with a session cookie. The app keeps auth and game sessions in Redis, and users, words, learning progress and the Korean dictionary in PostgreSQL. It looks words up in the Merriam-Webster API and writes example sentences with Cloudflare Workers AI. On the private deployment only, it also uses Google Cloud Text-to-Speech, Pixabay and Cloud Storage.

  client["<b>React client</b><br/>TanStack Query"]
  api["<b>FastAPI</b><br/>routers → services<br/>→ repositories<br/>SQLAlchemy 2.0, Alembic<br/>custom spaced-repetition<br/>scheduler"]
  redis["<b>Redis</b><br/>auth and game sessions"]
  postgres["<b>PostgreSQL</b><br/>users, words, progress<br/>Korean dictionary (beta)"]
  mw["<b>Merriam-Webster API</b><br/>English and Spanish"]
  cloudflare["<b>Cloudflare Workers AI</b><br/>example sentences (beta)"]
  private["<b>Private deployment only</b><br/>Google Text-to-Speech: audio<br/>Pixabay: image search<br/>Cloud Storage: saved files<br/>(audio and images in beta)"]

  client -->|"HTTPS / JSON,<br/>session cookie"| api
  api --> redis
  api --> postgres
  api --> mw
  api --> cloudflare
  api -.-> private

  classDef client fill:#d0bfff,stroke:#1e1e1e,color:#1e1e1e
  classDef api fill:#b2f2bb,stroke:#1e1e1e,color:#1e1e1e
  classDef redis fill:#ffc9c9,stroke:#1e1e1e,color:#1e1e1e
  classDef postgres fill:#a5d8ff,stroke:#1e1e1e,color:#1e1e1e
  classDef outside fill:#ffec99,stroke:#1e1e1e,color:#1e1e1e
  classDef oneOnly fill:#ffec99,stroke:#1e1e1e,color:#1e1e1e,stroke-dasharray:6 4
  class client client
  class api api
  class redis redis
  class postgres postgres
  class mw,cloudflare outside
  class private oneOnly
```

Dashed boxes and arrows exist on one deployment only.

`words`, `games` and `texts` are split into three layers, and the other modules use the ones they need:

- **Routers** handle HTTP only: they read the request, pass the logged-in user to a service, and map the service's errors to status codes.
- **Services** hold the rules, raise domain errors that know nothing about HTTP, and own the transaction: each write ends in a single commit.
- **Repositories** (`repository.py`) build the queries and never commit. Services only call `db.get` for a lookup by primary key.

`auth` has a router and a service: its sessions live in Redis, and it creates and finds accounts through `users`, a service without a router whose few queries are simple enough to stay in it. `audio`, `images` and `examples` have a router and a service but no repository: they store nothing in PostgreSQL of their own (examples are counted through `words`).

Some rules hold everywhere:

- Everything is async: SQLAlchemy 2.0 with psycopg 3, and the asyncio Redis client. CPU-bound work (bcrypt) runs in a thread so it does not block the event loop.
- One database session per request. Relationships are never lazy-loaded: queries load what they need explicitly, and a missing load fails loudly instead of running a hidden query.
- Data belongs to a user. A word or game session that belongs to someone else is reported exactly like one that does not exist.
- Dictionary providers sit behind one interface, so the Merriam-Webster API clients, the Korean dictionary imported into PostgreSQL and the mock ones are interchangeable. Text-to-speech engines (`audio/`), image search APIs (`images/`) and example generators (`examples/`) do the same.
- Generated audio is never stored before it's wanted. Each generation is held in Redis for 24 hours; saving the word uploads the chosen one, once, to Cloud Storage under the hash of its bytes, so trying voices costs no storage writes and a stored file never changes.
- A picked image is never stored before it's wanted either. Search results are the source's own thumbnails, cached in Redis for 24 hours; saving the word looks the picked image up again by its id, downloads it, shrinks it to a 512 px WebP and uploads it once. The server only downloads URLs the image API returned, never one the client sent.

## Tech stack

- Python 3.12
- FastAPI, Pydantic 2 and pydantic-settings, served by Uvicorn
- SQLAlchemy 2.0 (async) with psycopg 3, and Alembic for migrations
- PostgreSQL 18, with pg_trgm for Korean spelling suggestions
- Redis 7 for auth sessions and game sessions
- httpx for the Merriam-Webster API
- Google Cloud Text-to-Speech and Cloud Storage, for audio generation (beta)
- The Pixabay API and Pillow, for image search (beta)
- Cloudflare Workers AI (Gemma), for example sentences (beta)
- bcrypt for password hashing
- pytest and pytest-cov, ruff
- Docker, GitHub Actions and Google Cloud Run, with Neon for PostgreSQL and Upstash for Redis
- Sentry for error reporting on the demo

## Project structure

| Path | Responsibility |
| --- | --- |
| `main.py` | Creates the FastAPI app and includes the routers |
| `settings.py` | All configuration, read from environment variables and `.env` |
| `core/` | Database engine and session factory, Redis client, the `Language`, `AudioEngine`, `ImageSource`, `ExampleEngine` and `CountKind` enums shared by every module, and media storage: Cloud Storage uploads and files held in Redis until saved |
| `auth/` | Signup, login, logout, server-side sessions and the `get_current_user` dependency |
| `users/` | User model, password hashing and user lookups |
| `words/` | Dictionary search and the saved vocabulary |
| `games/` | Game sessions, answer grading, spaced repetition and per-user settings |
| `audio/` | Audio generation (beta): one synthesizer per engine (Google Cloud Text-to-Speech) and a mock, the voices, and the `/audio` routes |
| `images/` | Image search (beta): one search per source (Pixabay) and a mock, the 24-hour cache, a word's English meaning as the query, the download and WebP conversion, and the `/images` routes |
| `texts/` | Texts to read and learn words from (private deployments only): the `texts` table and the `/texts` routes, with a word form filled by AI from a phrase in a text |
| `examples/` | AI example sentences (beta), word forms filled from a text and translations of examples: one generator per provider (Cloudflare Workers AI) and a mock, the prompts, the checks on the answers and the errors shared by every AI route, and the `/examples` routes |
| `dictionary/` | One provider per language (`en/`, `es/`, `ko/`), the shared Merriam-Webster code (`merriam_webster/`), and the mock providers. `ko/` also holds the Korean tables and their import script ([ko/README.md](dictionary/ko/README.md)). [dictionary/README.md](dictionary/README.md) lists the steps for adding a language |
| `dictionary/fixtures/` | Made-up entries in each source's format, with sample audio and pictures, for tests and local development ([fixtures/README.md](dictionary/fixtures/README.md)) |
| `alembic/` | Database migrations |
| `tests/` | Unit tests (`tests/unit`) and API tests against real Postgres and Redis (`tests/api`) |
| `docs/` | Games API documentation and every setting (`configuration.md`) |
| `deploy/`, `Dockerfile`, `docker-entrypoint.sh` | Container image and Cloud Run settings |
| `.github/workflows/` | CI and the deploy workflow |

## Requirements

- Python 3.12
- [Docker](https://docs.docker.com/get-docker/), for PostgreSQL and Redis through the included `docker-compose.yml` (or servers of your own)
- _(Optional)_ [Merriam-Webster API](https://dictionaryapi.com) keys for Merriam-Webster's Collegiate® Dictionary and Spanish-English Dictionary. In mock mode the app uses a few made-up entries instead, so no keys are needed.
- _(Optional)_ The Korean dictionary's XML download, to search real Korean words outside mock mode. It needs no key; [dictionary/ko/README.md](dictionary/ko/README.md) shows how to import it.

## Local development setup

1. Create a virtual environment and install the dependencies:

   ```bash
   python3.12 -m venv venv
   source venv/bin/activate
   pip install -r requirements-dev.txt
   ```

   `requirements-dev.txt` includes `requirements.txt` and adds the test tools.

2. Start PostgreSQL and Redis:

   ```bash
   docker compose up -d
   ```

3. Create `.env` from the example:

   ```bash
   cp .env.example .env
   ```

   Its values work with `docker-compose.yml` and mock mode, so no API keys are needed. Every setting is described in [docs/configuration.md](docs/configuration.md).

4. Create the tables and the games:

   ```bash
   alembic upgrade head
   python -m games.seed
   ```

   The seed script is safe to run repeatedly. Run it again after changing `games/seed_data.py`.

5. Start the API:

   ```bash
   uvicorn main:app --reload
   ```

   The API runs on `http://localhost:8000`, with interactive documentation at `http://localhost:8000/docs`. Sign up through `POST /auth/signup` or the frontend, then search for one of the mocked words, `cat`, `wheel`, `brave`, `journey` or `although` in English, `gato`, `ballena`, `idioma`, `ecologista` or `vivir` in Spanish, `가게`, `가다`, `조용하다`, `아마` or `눈이 높다` in Korean. A search for any other word returns the list of mocked ones. `cat` and `gato` have audio and a picture, loaded straight from Wikimedia Commons and Lorem Picsum, so they need an internet connection.

   To try audio generation (beta), add `AUDIO_ENGINES=["google"]` to `.env`. In mock mode no Google account is needed: the edit form's "Generate audio" returns a short tone, and saved files go to a local `local-media/` folder that the API serves.

   To try AI examples (beta), add `EXAMPLE_GENERATORS=["cloudflare"]`. In mock mode no Cloudflare account is needed: the sparkles button next to a definition writes a made-up sentence, and the word `unwritable` shows the error. With `EXAMPLE_TRANSLATION=true` too, an empty translation field of a Spanish or Korean example gets a translate button that gives a made-up translation.

### Database migrations

After changing a model, generate a migration, read it before applying it (autogenerate misses some changes, such as data updates), then apply it. [alembic/README.md](alembic/README.md) describes the setup and the conventions.

```bash
alembic revision --autogenerate -m "describe the change"
alembic upgrade head
```

To connect to the local databases:

```bash
docker exec -it postgres-dev psql -U app_user -d language_app
docker exec -it redis-dev redis-cli
```

## Environment variables

Settings are read from the environment, then from `.env`. `.env.example` lists the ones local development needs, and [docs/configuration.md](docs/configuration.md) describes every setting, with its default.

## Testing

```bash
pytest                 # all tests
pytest tests/unit      # unit tests only, no database or Redis needed
pytest --cov           # with a coverage report (configured in .coveragerc)
```

- **Unit tests** cover the pure logic: scoring, spaced repetition, hints, multiple-choice options, word selection, schemas, the Merriam-Webster parsing, and reading and formatting the Korean dictionary.
- The Korean import and searches are tested against PostgreSQL with made-up XML and rows, among the API tests.
- **API tests** call the app over HTTP and need PostgreSQL and Redis from `docker compose up -d`. They create a separate `language_app_test` database and run every migration on it, so the migrations are tested too. Each test runs in a transaction that is rolled back afterwards, and Redis database 15 is flushed after each test, so the development data is never touched.
- Tests always use the mock dictionaries, the mock text-to-speech and the mock example generator, whatever `.env` says, and need no API keys or Google account. The run stops at once if the real ones are configured. API tests store generated audio in memory, never in a bucket.

Linting and formatting use [ruff](https://docs.astral.sh/ruff/), configured in `pyproject.toml`:

```bash
ruff check .           # lint
ruff format .          # format
```

New migrations are linted and formatted by ruff as Alembic writes them.

CI runs ruff and then the whole suite against PostgreSQL and Redis containers on every pull request and every push to `main`, and [pip-audit](https://pypi.org/project/pip-audit/) checks the pinned dependencies for known vulnerabilities. No type checker is configured yet.

Every new pull request also gets an AI review: Claude (through [Claude Code GitHub Actions](https://code.claude.com/docs/en/github-actions)) posts its findings as comments, following the rules and the review priorities in [`CLAUDE.md`](CLAUDE.md). Commenting `@claude` on a pull request asks it for another look or a question answered. It only comments: it can't edit, commit or push, and it never blocks a merge.

## API overview

- **Authentication:** server-side sessions. Logging in stores a random session id in Redis and sends it in an `HttpOnly`, `SameSite=Lax` cookie. Sessions last 30 days from login, however active the user is; logging out ends one at once. Passwords are hashed with bcrypt.
- **Documentation:** OpenAPI at `/docs` and `/redoc` when `DOCS_ENABLED` is on.
- **Resource groups:**

  | Prefix | Purpose |
  | --- | --- |
  | `/auth` | Signup, login, logout, the current user, and public settings for the frontend |
  | `/words` | Dictionary search and the user's saved vocabulary |
  | `/games` | Listing games, and starting, answering and finishing game sessions |
  | `/users/me/game-settings` | Spaced-repetition settings and presets |
  | `/audio` | Generating a word's audio and listing voices (beta; answers 404 unless `AUDIO_ENGINES` is set) |
  | `/images` | Searching for a word's image and suggesting what to search (beta; answers 404 unless `IMAGE_SEARCH_PROVIDERS` is set) |
  | `/examples` | Asking AI for an example sentence, and the examples left (beta; answers 404 unless `EXAMPLE_GENERATORS` is set), and `POST /examples/translate`: an example translated into English (private deployments only; answers 404 unless `EXAMPLE_TRANSLATION` is on too) |
  | `/texts` | Saving, listing, editing and deleting texts to read and learn words from, and `POST /texts/word-form`: a word form filled by AI from a phrase and its sentence, to check before saving (private deployments only; answers 404 unless `TEXTS_ENABLED` is on, and the word form unless `EXAMPLE_GENERATORS` is set too) |

- **Errors:** services raise domain errors, and each router maps them to a status code, for example 404 for a word that does not exist, 409 for a word already saved, and 503 when the dictionary is unavailable. Request validation errors are 422.

The API is built for the Language Power frontend only. [docs/games.md](docs/games.md) documents the games endpoints from a client's point of view.

## Deployment

```mermaid
flowchart TB
  accTitle: Deployment
  accDescr: The browser loads the React build from Netlify, which signs and proxies /api/* to the API container on Google Cloud Run. The API uses Neon for PostgreSQL, Upstash for Redis, the Merriam-Webster API and Cloudflare Workers AI. The private deployment adds Google Cloud Text-to-Speech, Cloud Storage and Pixabay, and the demo adds Sentry. GitHub Actions tests, builds and deploys the image.

  browser["<b>Browser</b>"]
  netlify["<b>Netlify</b><br/>React build (static files)<br/>signs and proxies /api/*"]
  actions["<b>GitHub Actions</b><br/>tests → build → deploy<br/>started by hand"]
  run["<b>Google Cloud Run</b><br/>API container<br/>max 1 instance<br/>on start: migrations →<br/>seed games → uvicorn"]
  upstash["<b>Upstash</b><br/>Redis, TLS"]
  neon["<b>Neon</b><br/>PostgreSQL"]
  apis["<b>Outside APIs</b><br/>Merriam-Webster<br/>Cloudflare Workers AI"]
  extra["<b>Private features</b><br/>Google Text-to-Speech<br/>Cloud Storage<br/>Pixabay"]
  sentry["<b>Sentry</b><br/>error reports"]

  browser --> netlify
  netlify -->|"/api/* (same origin)"| run
  actions -->|"Workload Identity<br/>Federation"| run
  run --> upstash
  run --> neon
  run --> apis
  run -.->|"private only"| extra
  run -.->|"demo only"| sentry
  netlify -.->|"/sentry, demo only"| sentry

  classDef client fill:#d0bfff,stroke:#1e1e1e,color:#1e1e1e
  classDef api fill:#b2f2bb,stroke:#1e1e1e,color:#1e1e1e
  classDef redis fill:#ffc9c9,stroke:#1e1e1e,color:#1e1e1e
  classDef postgres fill:#a5d8ff,stroke:#1e1e1e,color:#1e1e1e
  classDef outside fill:#ffec99,stroke:#1e1e1e,color:#1e1e1e
  classDef browser fill:#99e9f2,stroke:#1e1e1e,color:#1e1e1e
  classDef oneOnly fill:#ffec99,stroke:#1e1e1e,color:#1e1e1e,stroke-dasharray:6 4
  classDef ci fill:#e9ecef,stroke:#1e1e1e,color:#1e1e1e
  class browser browser
  class netlify client
  class actions ci
  class run api
  class upstash redis
  class neon postgres
  class apis outside
  class extra,sentry oneOnly
```

Dashed boxes and arrows exist on one deployment only. The public demo and the private deployment run the same code, each with its own Google Cloud project, database, Redis and secrets.

The browser only ever talks to the Netlify origin, so the session cookie stays first-party (`SameSite=Lax`) and the API needs no CORS in production. Running a single instance keeps migrations on startup safe.

- The `Dockerfile` builds a slim Python 3.12 image that runs as a non-root user. On start, `docker-entrypoint.sh` applies the migrations, syncs the games and starts Uvicorn.
- `.github/workflows/ci.yml` runs ruff, the tests and the dependency audit on every pull request and every push to `main`.
- `.github/workflows/demo-cleanup.yml` runs daily and deletes demo accounts older than `ACCOUNT_TTL_HOURS` with all their data, for days when no signup does it.
- `.github/workflows/deploy.yml` is started by hand. It runs the tests, builds and pushes the image, deploys it to Cloud Run, and checks that the new revision answers. GitHub authenticates to Google Cloud through Workload Identity Federation, so no service account key is stored anywhere.
- The same image runs as two deployments, each in its own Google Cloud project with its own database, Redis and secrets: a private one (signup closed) and the public demo (open signup, `/docs` on, errors reported to Sentry). The workflow's `target` input picks one, and `deploy/<target>.env.yaml` holds its settings.
- Audio generation runs on the private deployment only, with its own public-read bucket; the API's service account may only create files there. Generating can cost money and saving uses storage writes, so the app refuses to start with audio generation on, real APIs and open signup: the demo can't get it by accident.
- AI example sentences are allowed on the demo, but the app refuses to start with them on, real APIs and open signup unless both limits are set: examples per account and per day for everyone, per language, counted like dictionary searches. The daily limit keeps the demo within a share of Cloudflare's free daily allowance. The prompt treats the word and definition as data, and an answer is refused unless it's a short sentence in the word's language that uses the word.

## Related projects

- [language-power-client](https://github.com/marusyaganza/language-power-client): the React frontend of this version
- [language-power-v2](https://github.com/marusyaganza/language-power-v2): second version, a TypeScript monorepo with a GraphQL server and a Storybook design system
- [language-power-v1-client](https://github.com/marusyaganza/language-power-v1-client) and [language-power-v1-api](https://github.com/marusyaganza/language-power-v1-api): first version, an English-only app with an Express REST API

## Dictionary data

Definitions, examples, pronunciation audio and illustrations come from the [Merriam-Webster Dictionary API](https://dictionaryapi.com): Merriam-Webster's Collegiate® Dictionary and Spanish-English Dictionary, © Merriam-Webster Inc. They are fetched live when a user searches and never stored in this repository. This project is not affiliated with or endorsed by Merriam-Webster Inc.

Korean entries are adapted from the [Korean Learners' Dictionary (한국어기초사전)](https://krdict.korean.go.kr) of the National Institute of Korean Language, licensed under [CC BY-SA 2.0 KR](https://creativecommons.org/licenses/by-sa/2.0/kr/): its text is imported into each deployment's database, reformatted, with English parts of speech and selected fields, and credited in the app. Its pictures and recordings aren't openly licensed and aren't used. None of it is stored in this repository; the Korean fixtures are made up. This project is not affiliated with or endorsed by the National Institute of Korean Language.

Generated audio is made by Google Cloud Text-to-Speech on the private deployment and stored in its own bucket, not in this repository. The mock's tone (`audio/mock.mp3`) was made for this project.

AI example sentences are written by Cloudflare Workers AI when a user asks for one, and stored only as the user's own examples once they save the word.

## Limitations

- The personal deployment is private and signup is closed. The demo has open signup but strict limits (see [Demo](#demo)).
- Real dictionary lookups need your own Merriam-Webster API keys; mock mode only knows five made-up words per language.
- Korean is in beta. A conjugated form the dictionary doesn't list (먹었어요 for 먹다) isn't found yet, and Korean entries have no audio or pictures of their own.
- Audio generation is in beta, still experimental, and on the private deployment only. It runs by hand on the edit form, with Google Cloud Text-to-Speech as its one engine; when a word's generated audio is replaced, the old file stays in the bucket.
- Image search, texts and AI translation of examples are on the private deployment only too, so the demo doesn't show them.
- AI-written examples, translations and word forms can be wrong; each one is there to check and edit before saving.
- Rate limits are counted in memory, which is exact only because each deployment runs a single instance.
- The data model may still change.

## License

[MIT](LICENSE). It covers this repository only, not the dictionary content the app fetches or imports (see [Dictionary data](#dictionary-data)).
