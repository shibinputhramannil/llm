import asyncio

import pytest
from mcp.server.fastmcp.exceptions import ToolError

from prices_mcp.fetch import PriceError
from prices_mcp.server import mcp, reported


def test_exposes_the_price_tools() -> None:
    tools = {tool.name: tool for tool in asyncio.run(mcp.list_tools())}
    assert set(tools) == {"get_chicken_price", "get_gold_price", "get_commodity_price"}
    assert tools["get_commodity_price"].inputSchema["required"] == ["item"]


def test_passes_a_failure_on_as_a_tool_error() -> None:
    async def fail() -> None:
        raise PriceError("No rates right now.")

    with pytest.raises(ToolError, match="No rates right now"):
        asyncio.run(reported(fail()))
