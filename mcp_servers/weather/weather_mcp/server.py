"""MCP server that exposes the weather forecast as a tool."""

import os
from datetime import date, datetime
from typing import Annotated

import httpx2
from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from pydantic import Field
from starlette.requests import Request
from starlette.responses import JSONResponse

from weather_mcp.forecast import IST, TIMEOUT, Forecast, WeatherError, get_daily_forecast

PORT = int(os.getenv("PORT", "8000"))
mcp = FastMCP("keralaagent-weather", host="0.0.0.0", port=PORT, stateless_http=True)
# Shared, so that connections are reused: new ones are slow and sometimes dropped.
client = httpx2.AsyncClient(timeout=TIMEOUT)


@mcp.tool()
async def get_forecast(
    place: Annotated[str, Field(description="Town or district in English, such as Kozhikode")],
    day: Annotated[date, Field(description="Date as YYYY-MM-DD, from today to 7 days ahead")],
    state: Annotated[
        str, Field(description="State the place is in, in English, such as Kerala or Tamil Nadu")
    ],
) -> Forecast:
    """Get one day's land weather forecast (rain, temperature, wind) for a place in India.

    It has no wave, tide or sea-warning data.
    """
    try:
        return await get_daily_forecast(client, place, day, state, datetime.now(IST))
    except WeatherError as error:
        raise ToolError(str(error)) from error


@mcp.custom_route("/health", methods=["GET"])  # type: ignore[untyped-decorator]
async def health(_: Request) -> JSONResponse:
    return JSONResponse({"status": "ok"})


def main() -> None:
    mcp.run(transport="streamable-http")


if __name__ == "__main__":
    main()
