# Process-local (in-memory, single-worker) caching helpers. This is NOT the
# shared Redis cache described in redis.txt (cache:{endpoint}:{params_hash})
# and must never be used for anything that has to be consistent across API
# replicas - only for small, hot, read-heavy, tolerate-a-few-seconds-of-
# staleness lookups (e.g. static enum/reference data).
from __future__ import annotations  # lets type hints below be evaluated lazily (PEP 563)

import functools  # functools.wraps, to preserve the wrapped function's name/docstring through the decorator
from collections.abc import Awaitable, Callable  # typing the wrapped async function's shape
from typing import (  # Any for the generic misc cache; ParamSpec/TypeVar to type the decorator generically; cast for the narrowed return
    Any,
    ParamSpec,
    TypeVar,
    cast,
)

from cachetools import (
    TTLCache,  # the actual time-to-live LRU cache implementation this module wraps
)

from app.core.config import (
    settings,  # default TTL (settings.CACHE_TTL_SEC) when the caller doesn't override one
)

P = ParamSpec(
    "P"
)  # captures the wrapped function's parameter signature so the decorator is type-safe
T = TypeVar("T")  # captures the wrapped function's return type

_MISSING = (
    object()
)  # a unique sentinel distinct from any real cached value (including None), used below to detect a cache miss

# Process-local only. This does NOT coordinate across API replicas - that is
# what the shared Redis cache (redis.txt, cache:{endpoint}:{params_hash}) is
# for. Use this only for small, hot, read-heavy lookups where a few seconds
# of staleness per-process is fine (e.g. static enum/reference data), never
# for anything that must be consistent across instances or invalidated on
# write from another process.


def cached_locally(
    ttl: int | None = None,
    maxsize: int = 256,  # ttl in seconds (defaults to settings.CACHE_TTL_SEC below); maxsize bounds memory use per decorated function
) -> Callable[
    [Callable[P, Awaitable[T]]], Callable[P, Awaitable[T]]
]:  # returns a decorator that wraps an async function of the same signature
    def decorator(func: Callable[P, Awaitable[T]]) -> Callable[P, Awaitable[T]]:
        cache: TTLCache[str, T] = TTLCache(
            maxsize=maxsize, ttl=ttl or settings.CACHE_TTL_SEC
        )  # one cache instance per decorated function, created once at decoration time

        @functools.wraps(
            func
        )  # keeps func.__name__/__doc__ intact on the wrapper for introspection/debugging
        async def wrapper(*args: P.args, **kwargs: P.kwargs) -> T:
            key = f"{func.__qualname__}:{args!r}:{sorted(kwargs.items())!r}"  # cache key derived from the function identity plus its call arguments
            # A single .get() call, not "if key in cache: return cache[key]" -
            # that check-then-act pattern can race against TTLCache's own
            # expiry (the key can expire between the membership check and
            # the fetch), which raises KeyError on the second access.
            cached = cache.get(
                key, _MISSING
            )  # atomic lookup with a default, avoiding the check-then-act race described above
            if (
                cached is not _MISSING
            ):  # cache hit (note: `is not`, so a real cached None/False still counts as a hit)
                return cast(
                    T, cached
                )  # cast because TTLCache is typed generically as T but .get()'s default parameter widens the static type
            result = await func(
                *args, **kwargs
            )  # cache miss - actually call the wrapped async function
            cache[key] = (
                result  # store the fresh result for next time (subject to the cache's ttl/maxsize eviction)
            )
            return result  # return the freshly computed result to this caller

        return wrapper  # the decorated, cache-aware version of func

    return decorator  # the configurable decorator itself, parameterized by ttl/maxsize


def local_cache_key(*parts: object) -> str:
    return ":".join(
        str(part) for part in parts
    )  # joins arbitrary parts into one colon-delimited cache key string, for callers building keys manually


_misc_cache: TTLCache[str, Any] = TTLCache(
    maxsize=2048, ttl=settings.CACHE_TTL_SEC
)  # module-level singleton cache, separate from any per-function cache created by cached_locally


def get_local_cache() -> TTLCache[str, Any]:
    """A single shared process-local TTL cache for ad-hoc use outside the
    @cached_locally decorator pattern."""
    return _misc_cache  # exposes the singleton so callers can .get()/[]= into it directly for cases the decorator doesn't fit
