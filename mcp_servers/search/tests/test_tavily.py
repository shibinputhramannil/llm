import asyncio
import json
from collections.abc import Callable
from typing import Any

import httpx2
import pytest
from pydantic import SecretStr

from search_mcp.sarvam import MAX_TEXT, Result, SarvamSearch, SearchError
from search_mcp.server import Settings, choose_search
from search_mcp.tavily import TavilySearch, parse_day

PAGE = {
    "title": "Petrol price",
    "url": "https://www.example.com/petrol",
    "content": "Petrol is\n ₹113.79  per litre.",
    "published_date": "2026-12-25T04:00:00Z",
}


def search(handler: Callable[[httpx2.Request], httpx2.Response]) -> list[Result]:
    client = TavilySearch("test-key", transport=httpx2.MockTransport(handler))
    return asyncio.run(client.search("petrol price"))


def pages(*items: dict[str, Any]) -> Callable[[httpx2.Request], httpx2.Response]:
    return lambda _: httpx2.Response(200, json={"results": list(items)})


def test_sends_the_query_and_returns_the_pages() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        body = json.loads(request.read())
        assert str(request.url) == "https://api.tavily.com/search"
        assert request.headers["authorization"] == "Bearer test-key"
        assert (body["query"], body["search_depth"]) == ("petrol price", "basic")
        return httpx2.Response(200, json={"results": [PAGE]})

    [page] = search(handler)
    assert (page.name, page.date) == ("example.com", "2026-12-25")
    assert page.text == "Petrol is ₹113.79 per litre."


def test_skips_empty_and_unsafe_pages_and_shortens_long_ones() -> None:
    found = search(
        pages(
            {**PAGE, "content": None},
            {**PAGE, "url": "javascript:alert(1)"},
            {**PAGE, "content": "x" * 9000, "published_date": None},
        )
    )
    assert [(len(page.text), page.date) for page in found] == [(MAX_TEXT, None)]


@pytest.mark.parametrize(
    ("value", "day"),
    [
        ("Thu, 24 Dec 2026 10:00:00 GMT", "2026-12-24"),
        ("2026-12-24", "2026-12-24"),
        ("yesterday", None),
        (None, None),
    ],
)
def test_reads_dates(value: str | None, day: str | None) -> None:
    assert parse_day(value) == day


@pytest.mark.parametrize(
    ("status", "message"),
    [(401, "API key"), (429, "busy"), (432, "used up"), (433, "used up"), (500, "not available")],
)
def test_failures_are_explained(status: int, message: str) -> None:
    with pytest.raises(SearchError, match=message):
        search(lambda _: httpx2.Response(status, json={"detail": "secret"}))


@pytest.mark.parametrize("body", [b"not json", b"[]", b"{}", b'{"results": [1]}'])
def test_malformed_replies_are_a_failure(body: bytes) -> None:
    with pytest.raises(SearchError, match="not available"):
        search(lambda _: httpx2.Response(200, content=body))


def test_timeouts_and_empty_results_are_explained() -> None:
    def slow(_: httpx2.Request) -> httpx2.Response:
        raise httpx2.ReadTimeout("slow")

    with pytest.raises(SearchError, match="too long"):
        search(slow)
    with pytest.raises(SearchError, match="found nothing"):
        search(pages())


def test_tavily_is_preferred_when_its_key_is_set() -> None:
    both = Settings(tavily_api_key=SecretStr("a"), sarvam_api_key=SecretStr("b"))
    assert isinstance(choose_search(both), TavilySearch)
    only_sarvam = Settings(tavily_api_key=SecretStr(""), sarvam_api_key=SecretStr("b"))
    assert isinstance(choose_search(only_sarvam), SarvamSearch)
