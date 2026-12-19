"""Redis cache with automatic in-memory fallback so the app still runs without Redis."""
import json
import logging
import time
from typing import Any

log = logging.getLogger("agenthub.cache")


class Cache:
    def __init__(self, url: str):
        self.url = url
        self._redis = None
        self._mem: dict[str, tuple[float, str]] = {}
        self.backend = "memory"

    async def connect(self) -> None:
        try:
            import redis.asyncio as aioredis

            client = aioredis.from_url(self.url, decode_responses=True, socket_connect_timeout=1.5)
            await client.ping()
            self._redis = client
            self.backend = "redis"
        except Exception as exc:  # Redis down -> degrade gracefully
            log.warning("Redis unavailable (%s); using in-memory cache", exc)

    async def get(self, key: str) -> Any | None:
        if self._redis:
            try:
                raw = await self._redis.get(key)
                return json.loads(raw) if raw else None
            except Exception:
                return None
        item = self._mem.get(key)
        if item and item[0] > time.time():
            return json.loads(item[1])
        self._mem.pop(key, None)
        return None

    async def set(self, key: str, value: Any, ttl: int) -> None:
        raw = json.dumps(value, default=str)
        if self._redis:
            try:
                await self._redis.set(key, raw, ex=ttl)
                return
            except Exception:
                pass
        self._mem[key] = (time.time() + ttl, raw)

    async def close(self) -> None:
        if self._redis:
            await self._redis.aclose()
