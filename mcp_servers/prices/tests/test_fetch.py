import asyncio

import httpx2
import pytest

from prices_mcp.fetch import CACHE_SECONDS, Fetcher, PriceError

URL = "https://prices.example/list"


class Clock:
    now = 1000.0

    def __call__(self) -> float:
        return self.now


def fetcher(*replies: httpx2.Response | Exception) -> tuple[Fetcher, list[str], Clock]:
    queue, seen, clock = list(replies), [], Clock()

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(str(request.url))
        reply = queue.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    return Fetcher(httpx2.MockTransport(handler), clock), seen, clock


def test_reuses_a_recent_copy_and_then_fetches_again() -> None:
    old, new = httpx2.Response(200, text="old"), httpx2.Response(200, text="new")
    subject, seen, clock = fetcher(old, new)

    async def run() -> list[str]:
        first, second = await subject.get(URL), await subject.get(URL)
        clock.now += CACHE_SECONDS
        return [first, second, await subject.get(URL)]

    assert asyncio.run(run()) == ["old", "old", "new"]
    assert len(seen) == 2


@pytest.mark.parametrize(
    "failure", [httpx2.ConnectTimeout("slow"), httpx2.Response(503, text="busy")]
)
def test_tries_again_after_one_failure(failure: httpx2.Response | Exception) -> None:
    subject, seen, _ = fetcher(failure, httpx2.Response(200, text="prices"))
    assert asyncio.run(subject.get(URL)) == "prices"
    assert len(seen) == 2


def test_reports_a_site_that_stays_down_and_does_not_remember_it() -> None:
    down = httpx2.Response(500)
    subject, _, _ = fetcher(down, down, httpx2.Response(200, text="back"))

    async def run() -> str:
        with pytest.raises(PriceError, match="web_search"):
            await subject.get(URL)
        return await subject.get(URL)

    assert asyncio.run(run()) == "back"
