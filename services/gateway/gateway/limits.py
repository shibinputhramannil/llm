"""Request limits, so that one user cannot use up the free daily limits for everyone."""

import logging
import time
from collections.abc import Callable
from typing import Protocol

from redis.asyncio import Redis
from redis.exceptions import RedisError

logger = logging.getLogger("uvicorn.error")

MINUTE = 60
DAY = 24 * 60 * 60


class Counter(Protocol):
    async def add(self, key: str, seconds: int) -> int:
        """Count one more use of a key that is forgotten after this time, and return the total."""


class MemoryCounter:
    """For one gateway process. Counts are lost when it restarts."""

    def __init__(self, clock: Callable[[], float] = time.time) -> None:
        self._clock = clock
        self._counts: dict[str, tuple[float, int]] = {}

    async def add(self, key: str, seconds: int) -> int:
        now = self._clock()
        self._counts = {name: item for name, item in self._counts.items() if item[0] > now}
        expires, count = self._counts.get(key, (now + seconds, 0))
        self._counts[key] = (expires, count + 1)
        return count + 1


class RedisCounter:
    """Shared by every gateway process. Counts in memory while Redis is down."""

    def __init__(self, redis: Redis) -> None:
        self._redis = redis
        self._backup = MemoryCounter()

    async def add(self, key: str, seconds: int) -> int:
        try:
            async with self._redis.pipeline(transaction=True) as pipe:
                pipe.set(key, 0, ex=seconds, nx=True)
                pipe.incr(key)
                return int((await pipe.execute())[-1])
        except (RedisError, OSError) as error:
            logger.warning("redis failed: %s", type(error).__name__)
            return await self._backup.add(key, seconds)


class Limiter:
    def __init__(self, counter: Counter, clock: Callable[[], float] = time.time) -> None:
        self._counter = counter
        self._clock = clock

    async def seconds_to_wait(self, name: str, limit: int, window: int) -> int:
        """Count one use. Returns 0 if it is within the limit for the current window."""
        now = self._clock()
        count = await self._counter.add(f"limit:{name}:{int(now // window)}", window)
        return 0 if count <= limit else int(window - now % window) + 1
