# Async wrapper around HashiCorp Vault's KV v2 secrets engine. This is the
# ONLY place in the app that ever holds a raw credential secret in memory -
# Postgres and Redis only ever store a vault_ref pointing here.
from __future__ import (
    annotations,  # lets `-> VaultClient` (a forward reference within the class it's defined in) work as a return type
)

import asyncio  # asyncio.to_thread, since the underlying hvac client is synchronous and would otherwise block the event loop
from functools import (
    lru_cache,  # memoizes get_vault_client() so the same VaultClient instance is reused across the process
)

import hvac  # the (untyped, allow-listed in pyproject's mypy overrides) synchronous Vault client library this class wraps

from app.core.config import settings  # Vault address/auth credentials/mount point/timeout
from app.core.exceptions import (
    ExternalServiceError,  # raised when Vault is reachable but not authenticated
)


class VaultClient:
    """Thin async wrapper over Vault's KV v2 engine.

    credentials.vault_ref values (postgress.txt) are paths under
    settings.VAULT_SECRETS_MOUNT; the real secret never touches Postgres or
    Redis - only this reference does.
    """

    def __init__(self) -> None:
        # Constructing hvac.Client makes no network call, so this stays
        # synchronous. The AppRole login below DOES call out to Vault, so it
        # must never happen here - __init__ can't be awaited, and this class
        # is instantiated via a plain (sync) lru_cache factory. It's deferred
        # to _ensure_authenticated(), run on a thread on first actual use.
        self._client = hvac.Client(
            url=str(settings.VAULT_ADDR),  # Vault server base URL
            token=settings.VAULT_TOKEN,  # static token, if using dev-mode/token auth; None otherwise
            timeout=settings.VAULT_TIMEOUT_SEC,  # per-request timeout for the underlying HTTP client
        )
        self._use_approle = bool(
            not settings.VAULT_TOKEN
            and settings.VAULT_ROLE_ID
            and settings.VAULT_SECRET_ID  # AppRole is used only when there's no static token AND both AppRole credentials are present
        )

    async def _ensure_authenticated(self) -> None:
        if (
            not self._use_approle
        ):  # token auth was supplied directly to hvac.Client above - nothing more to do
            return
        authenticated = await asyncio.to_thread(
            self._client.is_authenticated
        )  # off-thread since hvac's is_authenticated() is a blocking network call
        if (
            authenticated
        ):  # already logged in from a previous call (hvac caches the resulting token internally)
            return
        # AppRole auth for UAT/production. VAULT_TOKEN (a static root/dev
        # token) is for local dev only - never set both.
        await asyncio.to_thread(
            self._client.auth.approle.login,  # exchanges role_id + secret_id for a short-lived Vault token, stored inside self._client
            role_id=settings.VAULT_ROLE_ID,
            secret_id=settings.VAULT_SECRET_ID,
        )

    async def check_connection(self) -> None:
        await self._ensure_authenticated()  # logs in via AppRole first if that's the configured auth mode
        authenticated = await asyncio.to_thread(
            self._client.is_authenticated
        )  # re-check post-login state
        if not authenticated:
            raise ExternalServiceError(
                "Vault client is not authenticated"
            )  # surfaced by app/core/startup.py as a failed "vault" dependency check

    async def put_secret(self, path: str, secret: dict[str, str]) -> str:
        """Writes {secret} under {mount}/{path} and returns the vault_ref to
        store in Postgres. The caller never keeps the raw secret around."""
        await self._ensure_authenticated()  # make sure we're logged in before writing
        await asyncio.to_thread(
            self._client.secrets.kv.v2.create_or_update_secret,  # KV v2 write - creates a new version if the path already has one
            path=path,  # the vault_ref itself - the path under the mount, not a full URL
            secret=secret,  # the actual secret material (e.g. {"username": ..., "password": ...})
            mount_point=settings.VAULT_SECRETS_MOUNT,  # the KV v2 mount (e.g. "wmi") this project's secrets live under
        )
        return path  # this is exactly what gets stored as credentials.vault_ref in Postgres

    async def get_secret(self, vault_ref: str) -> dict[str, str]:
        await self._ensure_authenticated()  # make sure we're logged in before reading
        response = await asyncio.to_thread(
            self._client.secrets.kv.v2.read_secret_version,  # KV v2 read - fetches the latest version by default
            path=vault_ref,  # the same path string that was stored as vault_ref
            mount_point=settings.VAULT_SECRETS_MOUNT,
        )
        data: dict[str, str] = response["data"][
            "data"
        ]  # KV v2's response nests the actual secret two levels deep under "data"
        return data  # the raw secret dict (e.g. {"username": ..., "password": ...}) - caller uses it immediately, never persists it

    async def close(self) -> None:
        await asyncio.to_thread(
            self._client.adapter.close
        )  # closes hvac's underlying requests session; called from app/main.py's lifespan shutdown


@lru_cache  # ensures one VaultClient (and its underlying connection/auth state) per process, not a new one per call
def get_vault_client() -> VaultClient:
    return VaultClient()
