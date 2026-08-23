from __future__ import annotations

import functools
from collections.abc import Awaitable, Callable
from typing import (
    Any,
    ParamSpec,
    TypeVar,
    cast,
)

from cachetools import (
    TTLCache,
)

from app.core.config import (
    settings,
)

P = ParamSpec("P")
T = TypeVar("T")

_MISSING = object()


def cached_locally(
    ttl: int | None = None,
    maxsize: int = 256,
) -> Callable[[Callable[P, Awaitable[T]]], Callable[P, Awaitable[T]]]:
    def decorator(func: Callable[P, Awaitable[T]]) -> Callable[P, Awaitable[T]]:
        cache: TTLCache[str, T] = TTLCache(maxsize=maxsize, ttl=ttl or settings.CACHE_TTL_SEC)

        @functools.wraps(func)
        async def wrapper(*args: P.args, **kwargs: P.kwargs) -> T:
            key = f"{func.__qualname__}:{args!r}:{sorted(kwargs.items())!r}"
            cached = cache.get(key, _MISSING)
            if cached is not _MISSING:
                return cast(T, cached)
            result = await func(*args, **kwargs)
            cache[key] = result
            return result

        return wrapper

    return decorator


def local_cache_key(*parts: object) -> str:
    return ":".join(str(part) for part in parts)


_misc_cache: TTLCache[str, Any] = TTLCache(maxsize=2048, ttl=settings.CACHE_TTL_SEC)


def get_local_cache() -> TTLCache[str, Any]:
    return _misc_cache
