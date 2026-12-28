import json
from collections.abc import Callable

import httpx2
import pytest
from fastapi.testclient import TestClient

from gateway.agent import AgentClient
from gateway.config import Settings
from gateway.main import create_app

Handler = Callable[[httpx2.Request], httpx2.Response]
QUESTION = {"text": "നാളെ മഴ പെയ്യുമോ?", "conversation_id": "conversation-1"}


def make_client(handler: Handler) -> TestClient:
    agent = AgentClient("http://agent.test", transport=httpx2.MockTransport(handler))
    return TestClient(create_app(Settings(), agent=agent))


def test_forwards_the_question_and_returns_the_answer() -> None:
    sources = [
        {"name": "Open-Meteo.com", "url": "https://open-meteo.com/", "date": None},
        {"name": "example.com", "url": "https://example.com/a", "date": "2026-12-24"},
    ]
    answer = {"reply": "മഴ പെയ്യാം.", "sources": sources}

    def handler(request: httpx2.Request) -> httpx2.Response:
        assert str(request.url) == "http://agent.test/chat"
        assert json.loads(request.read()) == {
            "message": QUESTION["text"],
            "conversation_id": "conversation-1",
        }
        return httpx2.Response(200, json=answer)

    response = make_client(handler).post("/ask", json=QUESTION)
    assert response.status_code == 200
    assert response.json() == answer


@pytest.mark.parametrize(
    ("upstream", "status", "message"),
    [
        (httpx2.Response(429, json={"detail": "Busy."}), 429, "Busy."),
        (httpx2.Response(422, json={"detail": [{"loc": []}]}), 422, "could not answer"),
        (httpx2.Response(500, text="Internal Server Error"), 502, "unexpected"),
        (httpx2.Response(200, json={"wrong": 1}), 502, "unexpected"),
    ],
)
def test_agent_errors_are_passed_on(upstream: httpx2.Response, status: int, message: str) -> None:
    response = make_client(lambda _: upstream).post("/ask", json=QUESTION)
    assert response.status_code == status
    assert message in response.json()["detail"]


@pytest.mark.parametrize(
    ("error", "status"), [(httpx2.ReadTimeout("slow"), 504), (httpx2.ConnectError("down"), 502)]
)
def test_unreachable_agent(error: Exception, status: int) -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        raise error

    assert make_client(handler).post("/ask", json=QUESTION).status_code == status


@pytest.mark.parametrize("change", [{"text": " "}, {"conversation_id": "bad id!"}])
def test_rejects_bad_requests(change: dict[str, str]) -> None:
    client = make_client(lambda _: httpx2.Response(500))
    assert client.post("/ask", json=QUESTION | change).status_code == 422
