import asyncio

from weather_mcp.server import mcp


def test_exposes_the_forecast_tool() -> None:
    [tool] = asyncio.run(mcp.list_tools())
    assert tool.name == "get_forecast"
    assert tool.inputSchema["required"] == ["place", "day", "state"]
