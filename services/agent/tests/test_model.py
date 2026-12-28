import asyncio
import json
from collections.abc import Callable
from typing import Any

import httpx2
import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from pydantic import SecretStr

from agent.calculator import calculate
from agent.config import Settings
from agent.model import build_model

GOOGLE = "https://generativelanguage.googleapis.com/v1beta/openai/"
HISTORY = [
    HumanMessage("2 + 2?"),
    AIMessage("", tool_calls=[{"name": "calculate", "args": {"expression": "2+2"}, "id": "c1"}]),
    ToolMessage("4", tool_call_id="c1"),
]


def run(
    monkeypatch: pytest.MonkeyPatch,
    status_of: Callable[[str], int],
    base_url: str = GOOGLE,
) -> tuple[AIMessage, list[dict[str, Any]]]:
    """Ask models "a" then "b", with a server that gives each the chosen status."""
    sent: list[dict[str, Any]] = []

    async def send(_: Any, request: httpx2.Request, **kwargs: Any) -> httpx2.Response:
        body = json.loads(request.content)
        sent.append(body)
        message = {"role": "assistant", "content": f"from {body['model']}"}
        reply = {
            "id": "1",
            "object": "chat.completion",
            "created": 1,
            "model": body["model"],
            "choices": [{"index": 0, "finish_reason": "stop", "message": message}],
        }
        return httpx2.Response(status_of(body["model"]), json=reply, request=request)

    monkeypatch.setattr(httpx2.AsyncClient, "send", send)
    settings = Settings(llm_base_url=base_url, llm_api_key=SecretStr("key"), llm_models="a, b")
    model = build_model(settings).bind_tools([calculate], tool_choice="auto")
    return asyncio.run(model.ainvoke(HISTORY)), sent


@pytest.mark.parametrize("status", [429, 503])
def test_falls_back_when_a_model_is_busy(monkeypatch: pytest.MonkeyPatch, status: int) -> None:
    reply, sent = run(monkeypatch, lambda name: status if name == "a" else 200)
    assert reply.text == "from b"
    # Tried once each, and the second model was offered the same tools.
    assert [body["model"] for body in sent] == ["a", "b"]
    assert sent[1]["tools"][0]["function"]["name"] == "calculate"


def test_signs_earlier_tool_calls_for_google_only(monkeypatch: pytest.MonkeyPatch) -> None:
    _, sent = run(monkeypatch, lambda _: 200)
    [call] = sent[0]["messages"][1]["tool_calls"]
    assert call["extra_content"]["google"]["thought_signature"]
    _, sent = run(monkeypatch, lambda _: 200, base_url="http://vllm.test/v1")
    assert "extra_content" not in sent[0]["messages"][1]["tool_calls"][0]
