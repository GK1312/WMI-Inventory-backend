# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this repository is

This is the **backend** implementation of WMI Inventory v3 — a FastAPI + Celery system for network
asset-discovery/inventory scanning. This directory (`backend/`) is its own git repository, nested inside
a parent `documentation/` folder that holds the full system design as `.txt` spec files
(`backend.txt`, `postgress.txt`, `redis.txt`, `deployement.txt`) plus a parent `CLAUDE.md` with the
overall architecture summary — read that parent file first; it already covers the big-picture system
design, locked-in tooling decisions (Poetry, Python 3.14, native vs Docker services, Vault dev-mode,
strict mypy, etc.) and per-environment run instructions. This file only adds what's specific to
navigating and extending the *code that actually exists* in this repo.

**Current state: only the starting scaffold exists.** Config, security primitives, secrets (Vault),
DB/Redis connection layers, logging/metrics/tracing, error handling, health checks, and the middleware
stack are built. There are no business modules yet — auth routes, scanning (targets/credentials/jobs),
results/dashboard, realtime (WebSocket), and Celery workers (C1/C2/C3 + beat) are all separate, later
tasks, to be built following `../backend.txt`'s module breakdown.

For run instructions (dev / interim two-laptop UAT stand-in / production) see
`documentation/project_run.md`; for installing PostgreSQL/Memurai/Vault natively see
`documentation/third_party_services_setup.md`.

## Commands (run from `backend/`)

```bash
poetry install                                   # install deps
poetry run uvicorn app.main:app --reload         # run API against natively-installed Postgres/Memurai/Vault
poetry run pytest                                # all tests
poetry run pytest tests/test_health.py           # single test file
poetry run pytest tests/test_health.py::test_liveness_ok  # single test
poetry run ruff check .                          # lint
poetry run black --check .                       # format check
poetry run mypy app tests                        # strict type check — pyproject.toml has no [tool.mypy] `files`,
                                                  #   so a bare `mypy app` silently skips tests/; always pass both
poetry run pre-commit install                    # enable git hooks (ruff --fix, black, mypy, basic hygiene checks)
poetry run alembic revision --autogenerate -m "" # new migration (currently a no-op: no ORM models yet)
poetry run alembic upgrade head
```

`pytest` runs with `--cov=app --cov-report=term-missing` by default (see `pyproject.toml`
`[tool.pytest.ini_options]`) and `asyncio_mode = "auto"`, so async test functions need no
`@pytest.mark.asyncio` decorator.

## Architecture of what's implemented

**Everything tunable flows through one `Settings` object** (`app/core/config.py`), loaded via
`pydantic-settings` from `.env.{ENVIRONMENT}`. It cross-validates JWT key material in a
`model_validator` (HS256 requires `JWT_SECRET` ≥32 chars; RS256 requires both
`JWT_PRIVATE_KEY`/`JWT_PUBLIC_KEY`) — so a misconfigured `.env` fails at import time, not at first
token use. `settings` is a module-level singleton (`get_settings()` is `lru_cache`d); import it rather
than constructing `Settings()` again.

**Middleware add-order is inverted from execution order — this is the single most counter-intuitive
thing in `app/main.py`.** Starlette makes the *last*-added middleware the *outermost* layer (runs first
on the request, last on the response), so to get the documented order
`RequestID → Logging → CORS → RateLimit → Metrics → ErrorHandler` the code adds them
`GZip → Metrics → RateLimit(register_rate_limiting) → CORS → AccessLog → RequestID → SecurityHeaders`
— i.e. exactly reversed, with `SecurityHeaders` added dead last so it's guaranteed outermost and
therefore present on every response including error responses. When adding a new middleware, reason
about *where in the reversed list to insert it*, not where it belongs in execution order.

**Every error response normalizes to one shape** regardless of source:
`{"error": {"code", "message", "details", "request_id"}}` (`app/core/handlers.py`). Four handlers cover
it: app-raised `AppError` subclasses, FastAPI's `RequestValidationError`, Starlette's `HTTPException`,
and a catch-all `Exception` handler (which logs the traceback but returns a deliberately vague message).
To signal an intentional error from route/service code, raise one of the `AppError` subclasses in
`app/core/exceptions.py` (`NotFoundError` 404, `ConflictError` 409, `ForbiddenError` 403,
`UnauthorizedError` 401, `ValidationAppError` 422, `ExternalServiceError` 503) — don't invent new ad hoc
error shapes.

**The primary/replica DB split is enforced by which dependency a route uses, not by convention**
(`app/core/database.py`): `get_db()` yields a session bound to `primary_engine` (writes and
read-after-write), `get_read_db()` yields one bound to `replica_engine` (all other reads). Both engines
use `NullPool` with `statement_cache_size=0` (`app/db/session.py`) because PgBouncer in transaction-mode
pooling does the real pooling and doesn't support asyncpg prepared statements across pooled connections
— don't add `DB_POOL_SIZE`-style settings, they'd be dead config. `app/db/migrations/env.py` runs
migrations synchronously over `psycopg` (swapping `+asyncpg` → `+psycopg` in the DSN) since Alembic
itself is sync; `target_metadata` is `Base.metadata` from `app/db/base.py`, currently empty (no ORM
models yet), so the first autogenerated migration will be a no-op.

**`app/core/vault.py`'s `VaultClient` is the only place a raw credential secret is ever held in
memory.** It wraps the synchronous `hvac` client with `asyncio.to_thread` for every network call
(construction itself is sync/cheap; the AppRole login and all reads/writes are deferred to first use via
`_ensure_authenticated()`, since `__init__` can't be awaited and the client is built through a plain
`lru_cache` factory `get_vault_client()`). Auth mode is picked automatically: static `VAULT_TOKEN` if
set (dev), else AppRole via `VAULT_ROLE_ID`/`VAULT_SECRET_ID` (UAT/prod) — never set both.
`put_secret`/`get_secret` operate on KV v2 paths under `settings.VAULT_SECRETS_MOUNT`; the returned
`path` *is* what gets stored as `credentials.vault_ref` in Postgres.

**`app/core/security.py` is crypto/token primitives only, not the auth module.** It provides
`hash_password`/`verify_password` (argon2 via passlib), `create_access_token`/`create_refresh_token`/
`decode_token` (JWT via python-jose, HS256 or RS256 per settings), and `revoke_token`/`is_token_revoked`
(backed by a Redis key `revoked_tokens:{jti}` with TTL matching the token's own remaining life — mirrors
`redis.txt`). The actual login/refresh/logout routes, user lookup, and `require_role()` dependency don't
exist yet; they'll be built on top of this module as a separate task.

**Two distinct caches exist and are not interchangeable** — `app/core/cache.py`'s
`cached_locally`/`get_local_cache()` is a per-process `cachetools.TTLCache`, only for small, hot,
tolerate-a-few-seconds-of-staleness lookups (e.g. static reference data); it does *not* coordinate
across API replicas. Anything that must be consistent across instances belongs in the shared Redis cache
(`redis.txt`'s `cache:{endpoint}:{params_hash}` convention) via `app/core/redis_client.py`'s
`redis_client` singleton, not this module.

**Health checks distinguish liveness from readiness on purpose** (`app/api/health.py`):
`/health/live` does zero dependency checks (a Redis/Postgres blip must never get every pod killed by
Kubernetes); `/health/ready` calls `app/core/startup.py`'s `connect_external_services()`, which probes
Postgres primary, Postgres replica, Redis, and Vault concurrently via `asyncio.gather` and *never
raises* — each probe's failure is caught individually and reported per-dependency (also mirrored into
the `EXTERNAL_SERVICE_UP` Prometheus gauge), so one dead dependency doesn't prevent reporting the others.
This same `connect_external_services()` call also runs once at startup in `app/main.py`'s lifespan.

**Test fixtures set fake-but-valid env vars in `tests/conftest.py`** before `app.core.config` is ever
imported (module import order matters here — the `os.environ.setdefault` calls must run first), so
`Settings()` validates successfully without needing real Postgres/Redis/Vault reachable. The `client`
fixture wraps the app in `httpx.AsyncClient` + `ASGITransport` rather than hitting a real running server.
Tests that need to exercise a real dependency should mock it directly rather than relying on the fake
conftest values pointing anywhere real.
