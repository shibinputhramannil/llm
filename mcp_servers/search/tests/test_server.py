import asyncio

from search_mcp.server import mcp


def test_exposes_the_search_tool() -> None:
    [tool] = asyncio.run(mcp.list_tools())
    assert tool.name == "web_search"
    assert tool.inputSchema["required"] == ["query"]
