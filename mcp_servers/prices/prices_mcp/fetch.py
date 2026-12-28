"""Page downloads with retries and a short cache."""

import time
from collections.abc import Callable

import httpx2
from pydantic import BaseModel

TIMEOUT = httpx2.Timeout(8, connect=3)
ATTEMPTS = 2
CACHE_SECONDS = 600


class PriceError(Exception):
    """A lookup failure whose message is written for the calling model."""


class Source(BaseModel):
    id: str
    name: str
    url: str
    date: str | None = None


class Fetcher:
    def __init__(
        self,
        transport: httpx2.AsyncBaseTransport | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._client = httpx2.AsyncClient(
            timeout=TIMEOUT,
            transport=transport,
            follow_redirects=True,
            headers={"User-Agent": "Mozilla/5.0 (compatible; VoiceAssistant/1.0)"},
        )
        self._clock = clock
        self._cache: dict[str, tuple[float, str]] = {}

    async def get(self, url: str) -> str:
        if (cached := self._cache.get(url)) and self._clock() - cached[0] < CACHE_SECONDS:
            return cached[1]
        for attempt in range(1, ATTEMPTS + 1):
            try:
                response = await self._client.get(url)
                response.raise_for_status()
            except httpx2.HTTPError as error:
                if attempt == ATTEMPTS:
                    raise PriceError(
                        "The official price site is not available right now. Use web_search."
                    ) from error
            else:
                self._cache[url] = (self._clock(), response.text)
                return response.text
        raise AssertionError("unreachable")
