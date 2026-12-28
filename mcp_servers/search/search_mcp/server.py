"""MCP server that exposes web search as a tool."""

import os
from typing import Annotated

from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from pydantic import BaseModel, Field, SecretStr
from pydantic_settings import BaseSettings
from starlette.requests import Request
from starlette.responses import JSONResponse

from search_mcp.sarvam import Result, SarvamSearch, SearchError
from search_mcp.tavily import TavilySearch


class Settings(BaseSettings):
    tavily_api_key: SecretStr = SecretStr("")
    sarvam_api_key: SecretStr = SecretStr("")


class SearchResults(BaseModel):
    sources: list[Result]


def choose_search(settings: Settings) -> TavilySearch | SarvamSearch:
    if key := settings.tavily_api_key.get_secret_value().strip():
        return TavilySearch(key)
    return SarvamSearch(settings.sarvam_api_key.get_secret_value().strip())


PORT = int(os.getenv("PORT", "8000"))
mcp = FastMCP("keralaagent-search", host="0.0.0.0", port=PORT, stateless_http=True)
search = choose_search(Settings())


@mcp.tool()
async def web_search(
    query: Annotated[
        str,
        Field(
            min_length=2,
            max_length=200,
            description="What to search for. Include the place, and the date for anything current",
        ),
    ],
) -> SearchResults:
    """Search the web. Returns text from up to eight pages, with each page's date if known.

    Use it for news, who holds an office, fuel, fish and meat prices, government schemes,
    exams, holidays, lottery results, sport, farming advice, history, geography and any other
    fact. For Kerala news and for fish, meat and fruit prices, make two calls at once, one in
    Malayalam and one in English, such as "മത്തി വില കിലോ ഡിസംബർ 2026" and "sardine price Kerala
    December 2026", because each finds different newspapers. Otherwise search in English.
    """
    try:
        return SearchResults(sources=await search.search(query))
    except SearchError as error:
        raise ToolError(str(error)) from error


@mcp.custom_route("/health", methods=["GET"])  # type: ignore[untyped-decorator]
async def health(_: Request) -> JSONResponse:
    return JSONResponse({"status": "ok"})


def main() -> None:
    mcp.run(transport="streamable-http")


if __name__ == "__main__":
    main()
