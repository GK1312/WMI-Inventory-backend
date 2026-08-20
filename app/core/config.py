# Central application configuration. Every tunable value in the whole app
# flows through this one Settings object - nothing is hard-coded elsewhere.
# Values come from environment variables / a per-environment .env file via
# pydantic-settings; see ../../.env.*.example for the full variable list.
from __future__ import (
    annotations,  # lets `-> Settings` (a forward reference to the class being defined) work as a return type
)

import os  # os.getenv, to read ENVIRONMENT before pydantic-settings itself is configured
from enum import (
    StrEnum,  # base class for the Environment enum (str-compatible, so "development" == Environment.DEVELOPMENT)
)
from functools import (
    lru_cache,  # memoizes get_settings() so Settings() is only constructed once per process
)
from typing import (
    Literal,  # restricts fields like LOG_LEVEL/JWT_ALGORITHM to an exact fixed set of string values
)

from pydantic import (  # typed/validated URL fields, and the cross-field validator decorator
    AnyHttpUrl,
    PostgresDsn,
    RedisDsn,
    model_validator,
)
from pydantic_settings import (  # the env-var-aware settings base class and its config object
    BaseSettings,
    SettingsConfigDict,
)


class Environment(StrEnum):
    DEVELOPMENT = "development"  # local dev, native services, dev-mode Vault
    UAT = "uat"  # interim two-laptop stand-in (see backend/documentation/project_run.md)
    PRODUCTION = "production"  # real deploy - AppRole Vault auth, no .env file, values injected by the pipeline


def _env_file_for_current_environment() -> str:
    """ENVIRONMENT selects which .env.{environment} file pydantic-settings
    loads. Real values are never committed - only .env.*.example files are.
    In UAT/production the file usually won't exist at all and every value
    comes from variables injected by the deploy pipeline / K8s Secret, which
    pydantic-settings picks up from the process environment regardless."""
    env = os.getenv(
        "ENVIRONMENT", Environment.DEVELOPMENT.value
    )  # read the raw env var directly (Settings isn't constructed yet, so this can't use settings.ENVIRONMENT)
    return f".env.{env}"  # e.g. ".env.development", ".env.uat", ".env.production"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=_env_file_for_current_environment(),  # which dotenv file to load, computed once at class-definition time
        env_file_encoding="utf-8",  # explicit encoding for the dotenv file read
        case_sensitive=True,  # env var names must match field names exactly (DATABASE_URL, not database_url)
        extra="ignore",  # unknown env vars in the file/environment are silently ignored rather than raising
    )

    # --- App ---
    ENVIRONMENT: Environment = (
        Environment.DEVELOPMENT
    )  # which of the three environments this process is running as
    APP_NAME: str = "wmi-inventory-api"  # used as the FastAPI app title and the OTel service name
    API_V1_PREFIX: str = (
        "/api/v1"  # every versioned route (including /health/*) is mounted under this prefix
    )
    DEBUG: bool = (
        False  # passed straight into FastAPI(debug=...); should be False outside local dev
    )
    LOG_LEVEL: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = (
        "INFO"  # controls both stdlib logging and structlog's filtering level
    )

    # --- Database - writes go to the primary, all other reads to the
    # replica (see postgress.txt: primary vs replica routing) ---
    DATABASE_URL: PostgresDsn  # primary Postgres connection string - writes and read-after-write go here (app/core/database.py: get_db)
    DATABASE_REPLICA_URL: PostgresDsn  # read replica connection string - all other reads go here (app/core/database.py: get_read_db)
    ALEMBIC_DATABASE_URL: PostgresDsn | None = (
        None  # optional override for migrations; falls back to DATABASE_URL if unset (see app/db/migrations/env.py)
    )
    DB_STATEMENT_CACHE_SIZE: int = 0  # must stay 0 behind PgBouncer transaction pooling
    # No DB_POOL_SIZE/DB_POOL_MAX_OVERFLOW: app/db/session.py always uses
    # NullPool (PgBouncer does the real pooling), so those settings would be
    # dead config that silently does nothing - see session.py's comment.

    # --- Redis (see redis.txt for the full key map) ---
    REDIS_URL: RedisDsn  # connection string for the single shared Redis/Memurai instance (queues, cache, locks, progress, pub/sub)
    CACHE_TTL_SEC: int = (
        60  # default TTL for both the shared Redis cache keys and app/core/cache.py's process-local cache
    )

    # --- Vault - secrets never live in Postgres or Redis (postgress.txt,
    # redis.txt); credentials store only a vault_ref pointing here. ---
    VAULT_ADDR: AnyHttpUrl  # base URL of the Vault server (app/core/vault.py connects here)
    VAULT_TOKEN: str | None = (
        None  # static token auth - dev mode only, mutually exclusive with the AppRole pair below
    )
    VAULT_ROLE_ID: str | None = None  # AppRole auth (UAT/production) - paired with VAULT_SECRET_ID
    VAULT_SECRET_ID: str | None = None  # AppRole auth (UAT/production) - paired with VAULT_ROLE_ID
    VAULT_SECRETS_MOUNT: str = (
        "wmi"  # KV v2 mount point under which every secret (credentials.vault_ref) is stored
    )
    VAULT_TIMEOUT_SEC: float = 5.0  # per-request timeout for the underlying hvac HTTP client

    # --- Auth / security ---
    # HS256 signs and verifies with one shared secret (JWT_SECRET). RS256 is
    # asymmetric - it needs a private key to sign and a *different* public
    # key to verify, so it uses JWT_PRIVATE_KEY/JWT_PUBLIC_KEY instead; a
    # single shared secret cannot be used for RS256, which is why these are
    # separate fields validated below rather than one being reused as both.
    JWT_SECRET: str | None = (
        None  # HS256 shared signing/verifying secret; required (>=32 chars) when JWT_ALGORITHM is HS256
    )
    JWT_PRIVATE_KEY: str | None = None  # RS256 signing key; required when JWT_ALGORITHM is RS256
    JWT_PUBLIC_KEY: str | None = None  # RS256 verifying key; required when JWT_ALGORITHM is RS256
    JWT_ALGORITHM: Literal["HS256", "RS256"] = (
        "HS256"  # which signing scheme app/core/security.py uses to create/verify tokens
    )
    ACCESS_TOKEN_EXPIRE_MIN: int = 15  # short-lived access token lifetime in minutes
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7  # longer-lived refresh token lifetime in days
    CORS_ALLOW_ORIGINS: list[AnyHttpUrl] = (
        []
    )  # exact origins the frontend is served from; passed to FastAPI's CORSMiddleware in app/main.py
    RATE_LIMIT_DEFAULT: str = (
        "100/minute"  # slowapi rate limit string applied to routes with no more specific limit
    )
    RATE_LIMIT_LOGIN: str = (
        "5/minute"  # tighter limit reserved for the (not-yet-built) login route, to slow brute-force attempts
    )

    # --- Observability ---
    OTEL_EXPORTER_OTLP_ENDPOINT: str | None = (
        None  # if unset, app/core/tracing.py's configure_tracing() is a no-op - tracing costs nothing without a collector
    )
    OTEL_TRACES_SAMPLE_RATE: float = (
        1.0  # fraction of traces to sample/export when tracing is enabled (1.0 = trace everything)
    )
    METRICS_ENABLED: bool = (
        True  # currently informational; Prometheus metrics collection itself is wired unconditionally in app/core/metrics.py
    )

    # --- Tunables shared with the future Celery workers (backend.txt) ---
    WORKER_CONCURRENCY: int = (
        8  # planned per-worker-process concurrency for C2/C3 (workers module doesn't exist yet)
    )
    L2_BATCH_SIZE: int = (
        200  # planned batch size C1 pushes IPs to the L2 queue in (matches backend.txt's "batches of 200")
    )
    FINGERPRINT_BUDGET_SEC: float = (
        3.0  # planned time budget for C2's 6 parallel classification probes per host
    )
    PING_RETRIES: int = 3  # planned retry count for the ICMP probe within fingerprinting
    WATCHDOG_INTERVAL_SEC: int = (
        15  # planned interval the Celery-beat watchdog task runs on (stuck jobs, busy-list recovery)
    )
    JOB_TIMEOUT_SEC: int = (
        240  # planned max lifetime for a scan job before the watchdog considers it stuck
    )

    @model_validator(
        mode="after"
    )  # runs after all individual fields have already been parsed/validated
    def _validate_jwt_key_material(self) -> Settings:
        if (
            self.JWT_ALGORITHM == "HS256"
        ):  # HS256 path: a single shared secret does both signing and verifying
            if (
                not self.JWT_SECRET or len(self.JWT_SECRET) < 32
            ):  # enforce a minimum secret strength, not just presence
                raise ValueError(
                    "JWT_SECRET is required and must be at least 32 characters for HS256"
                )
        elif (
            not self.JWT_PRIVATE_KEY or not self.JWT_PUBLIC_KEY
        ):  # RS256 path: both halves of the keypair must be present
            raise ValueError(
                f"JWT_PRIVATE_KEY and JWT_PUBLIC_KEY are required for {self.JWT_ALGORITHM}"
            )
        return (
            self  # model_validator(mode="after") must return the (possibly mutated) model instance
        )

    @property
    def is_production(self) -> bool:
        return (
            self.ENVIRONMENT is Environment.PRODUCTION
        )  # convenience flag for call sites that branch on prod vs non-prod behavior


@lru_cache  # ensures Settings() - which reads env vars/files and validates - runs exactly once per process, not on every import
def get_settings() -> Settings:
    return Settings()  # values are supplied by env vars / the .env file


settings = (
    get_settings()
)  # module-level singleton every other module imports (`from app.core.config import settings`)
