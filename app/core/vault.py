from __future__ import (
    annotations,
)

import asyncio
from functools import (
    lru_cache,
)

import hvac

from app.core.config import settings
from app.core.exceptions import (
    ExternalServiceError,
)


class VaultClient:

    def __init__(self) -> None:
        self._client = hvac.Client(
            url=str(settings.VAULT_ADDR),
            token=settings.VAULT_TOKEN,
            timeout=settings.VAULT_TIMEOUT_SEC,
        )
        self._use_approle = bool(
            not settings.VAULT_TOKEN and settings.VAULT_ROLE_ID and settings.VAULT_SECRET_ID
        )

    async def _ensure_authenticated(self) -> None:
        if not self._use_approle:
            return
        authenticated = await asyncio.to_thread(self._client.is_authenticated)
        if authenticated:
            return
        await asyncio.to_thread(
            self._client.auth.approle.login,
            role_id=settings.VAULT_ROLE_ID,
            secret_id=settings.VAULT_SECRET_ID,
        )

    async def check_connection(self) -> None:
        await self._ensure_authenticated()
        authenticated = await asyncio.to_thread(self._client.is_authenticated)
        if not authenticated:
            raise ExternalServiceError("Vault client is not authenticated")

    async def put_secret(self, path: str, secret: dict[str, str]) -> str:
        await self._ensure_authenticated()
        await asyncio.to_thread(
            self._client.secrets.kv.v2.create_or_update_secret,
            path=path,
            secret=secret,
            mount_point=settings.VAULT_SECRETS_MOUNT,
        )
        return path

    async def get_secret(self, vault_ref: str) -> dict[str, str]:
        await self._ensure_authenticated()
        response = await asyncio.to_thread(
            self._client.secrets.kv.v2.read_secret_version,
            path=vault_ref,
            mount_point=settings.VAULT_SECRETS_MOUNT,
        )
        data: dict[str, str] = response["data"]["data"]
        return data

    async def close(self) -> None:
        await asyncio.to_thread(self._client.adapter.close)


@lru_cache
def get_vault_client() -> VaultClient:
    return VaultClient()
