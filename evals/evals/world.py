"""A frozen copy of the outside world, so that every question has one known right answer.

The real MCP servers run in this process on recorded replies from the public sites, with the clock
stopped at the time of the recording. Web search returns written test pages, whose names and
figures are invented: a model that answers from memory gets them wrong.
"""

import json
from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager
from contextvars import ContextVar
from datetime import datetime, tzinfo
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx2
import prices_mcp.server as prices
import search_mcp.server as search
import seasafety_mcp.server as seasafety
import weather_mcp.server as weather
from langchain_core.tools import BaseTool, StructuredTool
from langchain_mcp_adapters.tools import load_mcp_tools
from mcp.shared.memory import create_connected_server_and_client_session
from prices_mcp.fetch import Fetcher
from search_mcp.sarvam import Result, SearchError

ROOT = Path(__file__).resolve().parent.parent
HTTP_FILE = ROOT / "recordings" / "http.json"
SEARCH_FILE = ROOT / "recordings" / "search.json"
SERVERS = (weather, prices, seasafety, search)

# The tools called while answering the current question.
tool_calls: ContextVar[list[str]] = ContextVar("tool_calls")


class ReplayTransport(httpx2.AsyncBaseTransport):
    """Answers requests from the recording, and refuses any other."""

    def __init__(self, pages: dict[str, str]) -> None:
        self._pages = pages
        self.missing: list[str] = []

    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        url = str(request.url)
        if url not in self._pages:
            self.missing.append(url)
            raise httpx2.ConnectError(f"Not recorded: {url}", request=request)
        return httpx2.Response(200, text=self._pages[url], request=request)


class TestPages:
    """Stands in for the web search client."""

    def __init__(self, topics: list[dict[str, Any]]) -> None:
        self._topics = topics

    async def search(self, query: str) -> list[Result]:
        words = query.casefold()
        for topic in self._topics:
            if any(keyword in words for keyword in topic["keywords"]):
                return [
                    Result(
                        id=str(number),
                        name=(urlsplit(page["url"]).hostname or "").removeprefix("www."),
                        **page,
                    )
                    for number, page in enumerate(topic["pages"], start=1)
                ]
        raise SearchError("The search found nothing. Try different words.")


def stopped_clock(moment: datetime) -> type[datetime]:
    class StoppedClock(datetime):
        @classmethod
        def now(cls, tz: tzinfo | None = None) -> datetime:  # type: ignore[override]
            return moment.astimezone(tz)

    return StoppedClock


def install(moment: datetime, transport: httpx2.AsyncBaseTransport) -> None:
    """Point the tool servers at the given clock and network."""
    clock = stopped_clock(moment)
    for server in (weather, prices, seasafety):
        server.datetime = clock
    prices.fetcher = Fetcher(transport=transport)
    weather.client = httpx2.AsyncClient(transport=transport)
    seasafety.client = httpx2.AsyncClient(transport=transport)


def logged(tool: BaseTool) -> BaseTool:
    """The same tool, noting each call in `tool_calls`."""
    assert isinstance(tool, StructuredTool) and tool.coroutine is not None
    run = tool.coroutine

    async def call(*args: Any, **kwargs: Any) -> Any:
        tool_calls.get().append(tool.name)
        return await run(*args, **kwargs)

    return tool.model_copy(update={"coroutine": call})


@asynccontextmanager
async def frozen_world() -> AsyncIterator[tuple[list[BaseTool], datetime, ReplayTransport]]:
    """The agent's tools, the time at which the world stands still, and the network."""
    recording = json.loads(HTTP_FILE.read_text(encoding="utf-8"))
    moment = datetime.fromisoformat(recording["recorded_at"])
    transport = ReplayTransport(recording["pages"])
    install(moment, transport)
    search.search = TestPages(json.loads(SEARCH_FILE.read_text(encoding="utf-8")))
    tools: list[BaseTool] = []
    async with AsyncExitStack() as stack:
        for server in SERVERS:
            session = await stack.enter_async_context(
                create_connected_server_and_client_session(server.mcp._mcp_server)
            )
            tools += [logged(tool) for tool in await load_mcp_tools(session)]
        yield tools, moment, transport
