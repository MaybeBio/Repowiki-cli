"""Process-wide shared HTTP clients and a small TTL cache for the MCP server.

The MCP server is long-lived, so network connections and repo metadata are
reused across tool calls instead of being rebuilt from scratch each time.
Set ``REPOWIKI_MCP_CACHE_TTL=0`` to disable caching.
"""

from __future__ import annotations

import os
import time
from typing import Any, Awaitable, Callable, Hashable

import httpx

DEFAULT_TTL = 300.0


def _env_ttl() -> float:
    raw = (os.environ.get("REPOWIKI_MCP_CACHE_TTL") or "").strip()
    if not raw:
        return DEFAULT_TTL
    try:
        value = float(raw)
    except ValueError:
        return DEFAULT_TTL
    return value if value >= 0 else DEFAULT_TTL


class Runtime:
    """Holds process-wide cached values and reusable network clients."""

    def __init__(
        self,
        *,
        ttl: float | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._ttl = _env_ttl() if ttl is None else ttl
        self._clock = clock
        self._cache: dict[Hashable, tuple[float, Any]] = {}
        self._http: dict[Hashable, httpx.AsyncClient] = {}

    @property
    def ttl(self) -> float:
        return self._ttl

    def clear(self) -> None:
        """Drop cached values and shared state (used by tests)."""
        self._cache.clear()
        self._http.clear()

    async def cached(
        self, key: Hashable, loader: Callable[[], Awaitable[Any]]
    ) -> Any:
        """Return the cached value for ``key``, loading it on a miss."""
        if self._ttl <= 0:
            return await loader()
        now = self._clock()
        entry = self._cache.get(key)
        if entry is not None and now - entry[0] < self._ttl:
            return entry[1]
        value = await loader()
        self._cache[key] = (self._clock(), value)
        return value

    def shared_http(self, key: Hashable, **kwargs: Any) -> httpx.AsyncClient:
        """Return a reused ``httpx.AsyncClient`` keyed by ``key``."""
        client = self._http.get(key)
        if client is None or client.is_closed:
            client = httpx.AsyncClient(**kwargs)
            self._http[key] = client
        return client

    def zread_http(self, lang: str) -> httpx.AsyncClient:
        from repowiki.services.zread.client import USER_AGENT

        return self.shared_http(
            ("zread", lang),
            timeout=30.0,
            headers={"User-Agent": USER_AGENT},
            cookies={"X-Locale": lang},
        )

    def devin_kwargs(self) -> dict[str, Any]:
        from repowiki.services.deepwiki.devin import DEFAULT_API_URL

        base_url = os.environ.get("DEEPWIKI_API_URL", DEFAULT_API_URL)
        return {
            "http": self.shared_http(
                ("devin", base_url), base_url=base_url, timeout=30.0
            )
        }

    def codewiki_http(self) -> httpx.AsyncClient:
        from repowiki.services.codewiki.client import USER_AGENT

        return self.shared_http(
            ("codewiki",), timeout=30.0, headers={"User-Agent": USER_AGENT}
        )

    async def deepwiki_call(
        self, factory: Callable[[], Any], call: Callable[[Any], Awaitable[Any]]
    ) -> Any:
        """Run ``call`` against a fresh DeepWiki client opened in this task.

        The DeepWiki MCP session owns an anyio cancel scope, which must be
        opened and closed in the same task; MCP request handlers run in
        different tasks, so the session cannot be shared across calls.
        """
        client = factory()
        opener = getattr(client, "open", None)
        if opener is not None:
            await opener()
        try:
            return await call(client)
        finally:
            closer = getattr(client, "close", None)
            if closer is not None:
                try:
                    await closer()
                except Exception:
                    pass

    async def aclose(self) -> None:
        clients = list(self._http.values())
        self._http.clear()
        for client in clients:
            try:
                await client.aclose()
            except Exception:
                pass


runtime = Runtime()
