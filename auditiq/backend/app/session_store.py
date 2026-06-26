"""
Redis-backed session store, with an in-memory fallback so a local demo
still works if Redis isn't running. Financial data lives ONLY here, scoped
to a TTL — no permanent database. State is converted to/from a JSON-safe
shape via app.agents.state.serialize_state / deserialize_state before
crossing the store boundary — see that module for why this conversion is
necessary (LangChain message objects and Pydantic models are not natively
JSON serializable).

The in-memory fallback is process-local and lost on restart — it exists
purely so a missing Redis server doesn't take the whole demo down. Once a
Redis failure is seen, this store stops retrying Redis for the rest of the
process lifetime (avoids paying a connection-timeout on every request) and
logs a single warning rather than failing silently.
"""
import json
import logging
import time

import redis.asyncio as redis
from redis.exceptions import RedisError

from app.agents.state import deserialize_state, serialize_state
from app.config import settings

logger = logging.getLogger(__name__)


class _InMemoryFallback:
    """TTL-respecting, process-local fallback. Not a substitute for Redis
    in any real deployment — only used when Redis is unreachable."""

    def __init__(self) -> None:
        self._data: dict[str, tuple[str, float]] = {}

    def setex(self, key: str, ttl: int, value: str) -> None:
        self._data[key] = (value, time.monotonic() + ttl)

    def get(self, key: str) -> str | None:
        entry = self._data.get(key)
        if entry is None:
            return None
        value, expires_at = entry
        if time.monotonic() > expires_at:
            self._data.pop(key, None)
            return None
        return value

    def delete(self, key: str) -> None:
        self._data.pop(key, None)

    def exists(self, key: str) -> bool:
        return self.get(key) is not None


class SessionStore:
    def __init__(self) -> None:
        self._redis = redis.from_url(settings.REDIS_URL, decode_responses=True)
        self._ttl = settings.SESSION_TTL_SECONDS
        self._fallback = _InMemoryFallback()
        self._redis_down = False

    def _mark_redis_down(self, exc: Exception) -> None:
        if not self._redis_down:
            logger.warning(
                "Redis unreachable (%s) — falling back to in-memory sessions "
                "for this process. Sessions will not survive a restart and "
                "won't be shared across multiple worker processes.",
                exc,
            )
        self._redis_down = True

    async def save(self, session_id: str, state: dict) -> None:
        safe = serialize_state(state)
        payload = json.dumps(safe, default=str)
        if not self._redis_down:
            try:
                await self._redis.setex(f"session:{session_id}", self._ttl, payload)
                return
            except RedisError as e:
                self._mark_redis_down(e)
        self._fallback.setex(f"session:{session_id}", self._ttl, payload)

    async def load(self, session_id: str) -> dict | None:
        if not self._redis_down:
            try:
                raw = await self._redis.get(f"session:{session_id}")
                return deserialize_state(json.loads(raw)) if raw else None
            except RedisError as e:
                self._mark_redis_down(e)
        raw = self._fallback.get(f"session:{session_id}")
        return deserialize_state(json.loads(raw)) if raw else None

    async def delete(self, session_id: str) -> None:
        if not self._redis_down:
            try:
                await self._redis.delete(f"session:{session_id}")
                return
            except RedisError as e:
                self._mark_redis_down(e)
        self._fallback.delete(f"session:{session_id}")

    async def exists(self, session_id: str) -> bool:
        if not self._redis_down:
            try:
                return bool(await self._redis.exists(f"session:{session_id}"))
            except RedisError as e:
                self._mark_redis_down(e)
        return self._fallback.exists(f"session:{session_id}")


session_store = SessionStore()
