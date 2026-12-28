"""Web search through Tavily, which has a free monthly plan."""

import re
from datetime import date
from email.utils import parsedate_to_datetime
from typing import Any
from urllib.parse import urlsplit

import httpx2

from search_mcp.sarvam import MAX_RESULTS, MAX_TEXT, UNAVAILABLE, Result, SearchError

BASE_URL = "https://api.tavily.com"
USED_UP = "The free web searches for this month are used up."
ERRORS = {
    401: "Web search rejected the API key.",
    429: "Web search is busy. Try again shortly.",
    432: USED_UP,
    433: USED_UP,
}


def parse_day(value: Any) -> str | None:
    """Tavily sends dates as "2026-12-24..." or "Thu, 24 Dec 2026 10:00:00 GMT"."""
    text = str(value or "")
    try:
        return date.fromisoformat(text[:10]).isoformat()
    except ValueError:
        pass
    try:
        return parsedate_to_datetime(text).date().isoformat()
    except ValueError:
        return None


def parse_results(body: Any) -> list[Result]:
    results = []
    for number, item in enumerate(body["results"], start=1):
        url = str(item.get("url") or "")
        text = re.sub(r"\s+", " ", item.get("content") or "").strip()
        if not text or urlsplit(url).scheme not in ("http", "https"):
            continue
        results.append(
            Result(
                id=str(number),
                name=(urlsplit(url).hostname or "").removeprefix("www."),
                title=item.get("title") or "",
                url=url,
                date=parse_day(item.get("published_date")),
                text=text[:MAX_TEXT],
            )
        )
    return results[:MAX_RESULTS]


class TavilySearch:
    def __init__(self, api_key: str, transport: httpx2.AsyncBaseTransport | None = None) -> None:
        self._client = httpx2.AsyncClient(
            base_url=BASE_URL,
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=httpx2.Timeout(12, connect=4),
            transport=transport,
        )

    async def search(self, query: str) -> list[Result]:
        request = {
            "query": query,
            # Costs one credit. "advanced" costs two.
            "search_depth": "basic",
            "chunks_per_source": 3,
            "max_results": MAX_RESULTS,
            "country": "india",
            "include_published_date": True,
        }
        try:
            response = await self._client.post("/search", json=request)
            if response.status_code != 200:
                raise SearchError(ERRORS.get(response.status_code, UNAVAILABLE))
            results = parse_results(response.json())
        except httpx2.TimeoutException as error:
            raise SearchError("The web search took too long.") from error
        except (httpx2.HTTPError, AttributeError, KeyError, TypeError, ValueError) as error:
            raise SearchError(UNAVAILABLE) from error
        if not results:
            raise SearchError("The search found nothing. Try different words.")
        return results
