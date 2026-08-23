from __future__ import (
    annotations,
)

import os
from enum import (
    StrEnum,
)
from functools import (
    lru_cache,
)
from typing import (
    Literal,
)

from pydantic import (
    AnyHttpUrl,
    PostgresDsn,
    RedisDsn,
    model_validator,
)
from pydantic_settings import (
    BaseSettings,
    SettingsConfigDict,
)


class Environment(StrEnum):
    DEVELOPMENT = "development"
    UAT = "uat"
    PRODUCTION = "production"


def _env_file_for_current_environment() -> str:
    env = os.getenv("ENVIRONMENT", Environment.DEVELOPMENT.value)
    return f".env.{env}"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=_env_file_for_current_environment(),
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )

    ENVIRONMENT: Environment = Environment.DEVELOPMENT
    APP_NAME: str = "wmi-inventory-api"
    API_V1_PREFIX: str = "/api/v1"
    DEBUG: bool = False
    LOG_LEVEL: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"

    DATABASE_URL: PostgresDsn
    DATABASE_REPLICA_URL: PostgresDsn
    ALEMBIC_DATABASE_URL: PostgresDsn | None = None
    DB_STATEMENT_CACHE_SIZE: int = 0

    REDIS_URL: RedisDsn
    CACHE_TTL_SEC: int = 60

    VAULT_ADDR: AnyHttpUrl
    VAULT_TOKEN: str | None = None
    VAULT_ROLE_ID: str | None = None
    VAULT_SECRET_ID: str | None = None
    VAULT_SECRETS_MOUNT: str = "wmi"
    VAULT_TIMEOUT_SEC: float = 5.0

    JWT_SECRET: str | None = None
    JWT_PRIVATE_KEY: str | None = None
    JWT_PUBLIC_KEY: str | None = None
    JWT_ALGORITHM: Literal["HS256", "RS256"] = "HS256"
    ACCESS_TOKEN_EXPIRE_MIN: int = 15
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7
    CORS_ALLOW_ORIGINS: list[AnyHttpUrl] = []
    RATE_LIMIT_DEFAULT: str = "100/minute"
    RATE_LIMIT_LOGIN: str = "5/minute"

    OTEL_EXPORTER_OTLP_ENDPOINT: str | None = None
    OTEL_TRACES_SAMPLE_RATE: float = 1.0
    METRICS_ENABLED: bool = True

    WORKER_CONCURRENCY: int = 8
    L2_BATCH_SIZE: int = 200
    FINGERPRINT_BUDGET_SEC: float = 3.0
    PING_RETRIES: int = 3
    WATCHDOG_INTERVAL_SEC: int = 15
    JOB_TIMEOUT_SEC: int = 240

    @model_validator(mode="after")
    def _validate_jwt_key_material(self) -> Settings:
        if self.JWT_ALGORITHM == "HS256":
            if not self.JWT_SECRET or len(self.JWT_SECRET) < 32:
                raise ValueError(
                    "JWT_SECRET is required and must be at least 32 characters for HS256"
                )
        elif not self.JWT_PRIVATE_KEY or not self.JWT_PUBLIC_KEY:
            raise ValueError(
                f"JWT_PRIVATE_KEY and JWT_PUBLIC_KEY are required for {self.JWT_ALGORITHM}"
            )
        return self

    @property
    def is_production(self) -> bool:
        return self.ENVIRONMENT is Environment.PRODUCTION


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
