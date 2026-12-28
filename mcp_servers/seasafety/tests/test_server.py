import asyncio

from seasafety_mcp.server import mcp


def test_exposes_the_warnings_tool() -> None:
    [tool] = asyncio.run(mcp.list_tools())
    assert tool.name == "get_sea_warnings"
    assert tool.inputSchema["required"] == ["day"]
