"""MCP server that exposes official Kerala market prices as tools."""

import os
from collections.abc import Awaitable
from datetime import datetime, timedelta, timezone
from typing import Annotated

from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from pydantic import Field
from starlette.requests import Request
from starlette.responses import JSONResponse

from prices_mcp.chicken import ChickenPrices, chicken_prices
from prices_mcp.ecostat import CommodityPrices, commodity_prices
from prices_mcp.fetch import Fetcher, PriceError
from prices_mcp.gold import GoldPrices, gold_prices

IST = timezone(timedelta(hours=5, minutes=30))

PORT = int(os.getenv("PORT", "8000"))
mcp = FastMCP("keralaagent-prices", host="0.0.0.0", port=PORT, stateless_http=True)
fetcher = Fetcher()


async def reported[T](lookup: Awaitable[T]) -> T:
    """Turn a failed lookup into a tool error that the model can read."""
    try:
        return await lookup
    except PriceError as error:
        raise ToolError(str(error)) from error


@mcp.tool()
async def get_chicken_price() -> ChickenPrices:
    """Get today's live broiler chicken rate for every district in Kerala."""
    return await reported(chicken_prices(fetcher))


@mcp.tool()
async def get_gold_price() -> GoldPrices:
    """Get today's gold (22K, 18K) and silver rate in Kerala."""
    return await reported(gold_prices(fetcher))


@mcp.tool()
async def get_commodity_price(
    item: Annotated[
        str, Field(description="One item in English, such as tomato, small onion or black pepper")
    ],
) -> CommodityPrices:
    """Get official daily Kerala prices for one item.

    Covers vegetables, tubers, rice, pulses, sugar, milk, eggs, cooking oils, spices, coconut,
    copra, rubber, arecanut, cardamom, cashew, coffee, tea and cocoa. It does not cover fish,
    meat, fuel or fruit, including Nendran bananas: use web_search for those.
    """
    return await reported(commodity_prices(fetcher, item, datetime.now(IST).date()))


@mcp.custom_route("/health", methods=["GET"])  # type: ignore[untyped-decorator]
async def health(_: Request) -> JSONResponse:
    return JSONResponse({"status": "ok"})


def main() -> None:
    mcp.run(transport="streamable-http")


if __name__ == "__main__":
    main()
