# Configuration

Settings are read from the environment, then from `.env`. Names are case-insensitive.

| Variable | Default | Purpose |
| --- | --- | --- |
| `DATABASE_URL` | local `docker-compose.yml` database | PostgreSQL URL; must use the `postgresql+psycopg://` driver |
| `REDIS_URL` | `redis://localhost:6379/0` | Redis URL; `rediss://user:password@host:port` for TLS |
| `USE_MOCKS` | `false` | `true` serves made-up dictionary entries (tests and local development); `false` calls the real Merriam-Webster API |
| `ENABLED_LANGUAGES` | every language | JSON list of the languages this deployment offers, e.g. `["en", "es"]`. Requests in any other language are rejected (422), and `GET /auth/config` lists these for the frontend |
| `ENGLISH_API_KEY`, `SPANISH_API_KEY` | none | Merriam-Webster keys; required when `USE_MOCKS` is `false` |
| `SIGNUP_ENABLED` | `true` | Whether `POST /auth/signup` creates accounts |
| `COOKIE_SECURE` | `false` | Send the session cookie over HTTPS only; `true` in production |
| `SESSION_TTL_SECONDS` | 30 days | Session lifetime, from login. Activity doesn't extend it |
| `SESSION_COOKIE_NAME` | `session_id` | Name of the session cookie |
| `DOCS_ENABLED` | `true` | Serve `/docs`, `/redoc` and `/openapi.json`; `false` in production |
| `ROOT_PATH` | empty | The prefix a proxy strips before forwarding (`/api` behind Netlify), so `/docs` works through it |
| `CORS_ORIGINS` | `["http://localhost:5173"]` | JSON list of browser origins allowed to call the API; `[]` turns CORS off |
| `PROXY_SIGNATURE_SECRET` | none | Secret shared with the Netlify proxy: every route except `/health` then requires its `X-Nf-Sign` signature. Unset: nothing is checked (local development) |
| `LOGIN_ATTEMPT_LIMIT`, `LOGIN_ATTEMPT_WINDOW_SECONDS` | 5, 15 minutes | Login attempts per email (per IP and email where the IP is known); a successful login starts the count over |
| `SIGNUP_LIMIT`, `SIGNUP_WINDOW_SECONDS` | 30, 1 hour | Signups from everyone together |
| `SIGNUP_IP_LIMIT`, `LOGIN_IP_LIMIT` | 5, 30 | Signups and login attempts from one IP, in `SIGNUP_WINDOW_SECONDS` and `LOGIN_ATTEMPT_WINDOW_SECONDS`, where the IP is known (behind the signed proxy) |
| `REQUEST_IP_LIMIT`, `REQUEST_IP_WINDOW_SECONDS` | 300, 5 minutes | Requests from one IP to any route except `/health`, where the IP is known |
| `SEARCHES_PER_LANGUAGE` | none | Dictionary searches per language an account may make; unset: unlimited |
| `DAILY_SEARCHES_PER_LANGUAGE` | none | Dictionary searches per language per UTC day, for everyone together |
| `DAILY_SIGNUP_LIMIT` | none | New accounts per UTC day |
| `ACCOUNT_TTL_HOURS` | none | Accounts older than this are logged out and deleted at the next signup |
| `MAX_WORDS_PER_USER` | none | Saved words per account |
| `AUDIO_ENGINES` | `[]` | Beta. JSON list of the engines that can generate a word's audio, e.g. `["google"]`; `GET /auth/config` lists them. `[]` or no value: off, and the `/audio` routes answer 404. Private deployments only: with real APIs (`USE_MOCKS=false`) the app refuses to start if `SIGNUP_ENABLED` is also `true`. Google credentials come from the environment (on Cloud Run, the service account); with mocks, a short tone stands in |
| `IMAGE_SEARCH_PROVIDERS` | `[]` | Beta. JSON list of the image search APIs a word's image can be picked from, e.g. `["pixabay"]`; `GET /auth/config` says whether image search is on (`image_search`). `[]` or no value: off, and the `/images` routes answer 404. Private deployments only, with the same startup check as `AUDIO_ENGINES` |
| `PIXABAY_API_KEY` | none | Pixabay API key; required when `IMAGE_SEARCH_PROVIDERS` has `pixabay` and `USE_MOCKS` is `false` |
| `IMAGE_SAFE_SEARCH` | `true` | Ask image search APIs for images suitable for all ages only |
| `MEDIA_BUCKET` | none | Public-read Cloud Storage bucket for generated audio and picked images; required when `AUDIO_ENGINES` or `IMAGE_SEARCH_PROVIDERS` is on and `USE_MOCKS` is `false`. Unset with mocks on: files go to `local-media/`, served by the API under `/media` |
| `EXAMPLE_GENERATORS` | `[]` | Beta. JSON list of the AI providers that can write example sentences, e.g. `["cloudflare"]`; `GET /auth/config` says whether it's on (`example_generation`). `[]` or no value: off, and the `/examples` routes answer 404. Allowed on public deployments, but with real APIs (`USE_MOCKS=false`) and `SIGNUP_ENABLED=true` the app refuses to start unless `EXAMPLES_PER_LANGUAGE` and `DAILY_EXAMPLES_PER_LANGUAGE` are set |
| `EXAMPLE_TRANSLATION` | `false` | Translating an example into English with AI, on the engine in `EXAMPLE_GENERATORS` (the app refuses to start without one); `GET /auth/config` says whether it's on (`example_translation`). `false`: its route answers 404. Private deployments only: with real APIs (`USE_MOCKS=false`) the app refuses to start if `SIGNUP_ENABLED` is also `true` |
| `TEXTS_ENABLED` | `false` | Texts to read and save words from (`/texts`); `GET /auth/config` says whether they're on (`texts`). `false`: the `/texts` routes answer 404. Private deployments only: with real APIs (`USE_MOCKS=false`) the app refuses to start if `SIGNUP_ENABLED` is also `true` |
| `CLOUDFLARE_ACCOUNT_ID`, `CLOUDFLARE_API_TOKEN` | none | Cloudflare account and an API token limited to Workers AI; required when `EXAMPLE_GENERATORS` has `cloudflare` and `USE_MOCKS` is `false` |
| `EXAMPLES_PER_LANGUAGE` | none | Generated examples per language an account may ask for; unset: unlimited |
| `DAILY_EXAMPLES_PER_LANGUAGE` | none | Generated examples per language per UTC day, for everyone together |
| `EXAMPLE_REQUESTS_PER_MINUTE` | none | Generated examples an account may ask for in a minute |
| `SENTRY_DSN` | none | Report errors to Sentry; unset sends nothing |
| `SENTRY_ENVIRONMENT` | `local` | Environment name on Sentry events |
| `SENTRY_RELEASE` | none | The release on Sentry events; the Docker image sets it to the commit it was built from |

The production values that are not secret are in [deploy/personal.env.yaml](../deploy/personal.env.yaml) and [deploy/demo.env.yaml](../deploy/demo.env.yaml). Secrets are kept in Google Secret Manager and are never part of the repository or the image.
