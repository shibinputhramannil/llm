"""MCP server that exposes official sea warnings as a tool."""

import os
from datetime import date, datetime
from typing import Annotated

import httpx2
from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from pydantic import Field
from starlette.requests import Request
from starlette.responses import JSONResponse

from seasafety_mcp.warnings import IST, TIMEOUT, SeaWarnings, WarningError, sea_warnings

PORT = int(os.getenv("PORT", "8000"))
mcp = FastMCP("keralaagent-seasafety", host="0.0.0.0", port=PORT, stateless_http=True)
client = httpx2.AsyncClient(
    timeout=TIMEOUT, headers={"User-Agent": "Mozilla/5.0 (compatible; VoiceAssistant/1.0)"}
)


@mcp.tool()
async def get_sea_warnings(
    day: Annotated[date, Field(description="The day the user wants to go to sea, YYYY-MM-DD")],
) -> SeaWarnings:
    """Get the official fishermen's notice and high-wave notice for the Kerala coast.

    Use it for any question about going to sea, fishing trips, waves or the state of the sea.
    """
    try:
        return await sea_warnings(client, day, datetime.now(IST))
    except WarningError as error:
        raise ToolError(
            f"{error} Tell the user to check with INCOIS or the Kerala disaster management "
            "authority, and give no other warning or assurance."
        ) from error


@mcp.custom_route("/health", methods=["GET"])  # type: ignore[untyped-decorator]
async def health(_: Request) -> JSONResponse:
    return JSONResponse({"status": "ok"})


def main() -> None:
    mcp.run(transport="streamable-http")


if __name__ == "__main__":
    main()
