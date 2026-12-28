"""HTTP API for the agent."""

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable
from typing import Annotated, Literal

import openai
from fastapi import FastAPI, HTTPException
from langchain_mcp_adapters.client import MultiServerMCPClient
from langgraph.errors import GraphRecursionError
from pydantic import BaseModel, StringConstraints

from agent.config import Settings
from agent.graph import Answer, Graph, answer, build_graph
from agent.model import build_model

logger = logging.getLogger("uvicorn.error")

GraphFactory = Callable[[], Awaitable[Graph]]


class ChatRequest(BaseModel):
    message: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
    conversation_id: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9-]{8,64}$")]


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"


async def connect(settings: Settings) -> Graph:
    """Load the MCP tools and build the graph."""
    urls = {
        "weather": settings.weather_mcp_url,
        "prices": settings.prices_mcp_url,
        "search": settings.search_mcp_url,
        "seasafety": settings.seasafety_mcp_url,
    }
    client = MultiServerMCPClient(
        {name: {"transport": "streamable_http", "url": url} for name, url in urls.items()}
    )
    return build_graph(build_model(settings), await client.get_tools())


def create_app(settings: Settings | None = None, factory: GraphFactory | None = None) -> FastAPI:
    config = settings or Settings()
    make_graph = factory or (lambda: connect(config))
    app = FastAPI(title="KeralaAgent Agent", version="0.1.0")
    lock = asyncio.Lock()
    graph: Graph | None = None

    async def get_graph() -> Graph:
        # Built on first use, so the service starts even if a tool server is down.
        nonlocal graph
        async with lock:
            if graph is None:
                graph = await make_graph()
            return graph

    @app.get("/health")
    async def health() -> HealthResponse:
        return HealthResponse()

    @app.post("/chat")
    async def chat(request: ChatRequest) -> Answer:
        started = time.perf_counter()
        try:
            current = await get_graph()
        except Exception as error:
            logger.warning("could not load tools: %s", type(error).__name__)
            raise HTTPException(503, "The assistant's tools are not available.") from error
        try:
            result = await answer(current, request.message, request.conversation_id)
        except openai.RateLimitError as error:
            raise HTTPException(429, "The language model is busy. Try again shortly.") from error
        except openai.APITimeoutError as error:
            raise HTTPException(504, "The language model took too long to reply.") from error
        except openai.APIStatusError as error:
            logger.warning("language model returned %d", error.status_code)
            detail = {
                402: "The language model account has run out of credits.",
                403: "The language model rejected the API key.",
            }.get(error.status_code, "The language model failed. Try again.")
            raise HTTPException(503 if error.status_code in (402, 403) else 502, detail) from error
        except (openai.APIError, GraphRecursionError) as error:
            logger.warning("agent failed: %s", type(error).__name__)
            raise HTTPException(502, "The assistant could not answer. Try again.") from error
        # Never log the message or reply: they can contain personal details.
        elapsed_ms = (time.perf_counter() - started) * 1000
        logger.info("chat sources=%d ms=%.0f", len(result.sources), elapsed_ms)
        return result

    return app


app = create_app()
