import asyncio
import json
from collections.abc import Callable
from typing import Any

import httpx2
import pytest

from search_mcp.sarvam import AGENT_NAME, MAX_RESULTS, MAX_TEXT, SarvamSearch, SearchError

PAGE = {
    "cite_id": "ab12",
    "title": "Petrol price",
    "url": "https://www.example.com/petrol",
    "published_date": "2026-12-25T04:00:00Z",
    "highlights": ["Petrol is\n ₹113.79", "per litre."],
}


def stream(*events: dict[str, Any]) -> httpx2.Response:
    lines = "".join(f"data: {json.dumps(event)}\n\n" for event in events)
    return httpx2.Response(200, text=f": ping\n\n{lines}data: [DONE]\n\n")


def results(*pages: dict[str, Any]) -> dict[str, Any]:
    return {"type": "tool-output-available", "output": {"results": list(pages)}}


class FakeSarvam:
    """Stands in for the Managed Agents API."""

    def __init__(self, *events: dict[str, Any], agents: list[str] | None = None) -> None:
        self.events = events
        self.agents = {name: f"agent-{name}" for name in agents or []}
        self.failures: dict[str, Callable[[], httpx2.Response]] = {}
        self.calls: list[str] = []
        self.queries: list[str] = []

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        call = f"{request.method} {request.url.path}"
        self.calls.append(call)
        if call in self.failures:
            return self.failures[call]()
        body = json.loads(request.content) if request.content else {}
        if call == "GET /v2/agents":
            agents = [{"id": id_, "name": name} for name, id_ in self.agents.items()]
            return httpx2.Response(200, json={"data": agents})
        if call == "POST /v2/agents":
            self.agents[body["name"]] = "agent-new"
            return httpx2.Response(201, json={"id": "agent-new"})
        if call == "POST /v1/conversations":
            known = body["agentId"] in self.agents.values()
            return httpx2.Response(201 if known else 404, json={"id": "session-1"})
        if call == "POST /v1/responses":
            self.queries.append(body["message"]["parts"][0]["text"])
            return stream(*self.events)
        return httpx2.Response(200, json={})


def search(fake: FakeSarvam, *queries: str, api_key: str = "key") -> list[Any]:
    async def run() -> list[Any]:
        client = SarvamSearch(api_key, httpx2.MockTransport(fake))
        found = [await client.search(query) for query in queries or ("petrol",)]
        await asyncio.sleep(0)  # Let the clean-up run.
        await asyncio.gather(*client._cleanups)
        return found

    return asyncio.run(run())


def test_returns_the_text_link_and_date_of_each_page() -> None:
    fake = FakeSarvam({"type": "start"}, results(PAGE), agents=[AGENT_NAME])
    [[result]] = search(fake, "petrol price Kozhikode")
    assert result.text == "Petrol is ₹113.79 per litre."
    assert (result.name, result.date) == ("example.com", "2026-12-25")
    assert result.url == "https://www.example.com/petrol"
    assert fake.queries == ["petrol price Kozhikode"]


def test_creates_and_deploys_the_agent_only_once() -> None:
    fake = FakeSarvam(results(PAGE), agents=["someone-elses-agent"])
    search(fake, "one", "two")
    assert fake.calls.count("POST /v2/agents") == 1
    assert "POST /v2/agents/agent-new/deploy" in fake.calls
    assert len(fake.queries) == 2


def test_reuses_the_agent_from_an_earlier_run() -> None:
    fake = FakeSarvam(results(PAGE), agents=[AGENT_NAME])
    search(fake)
    assert "POST /v2/agents" not in fake.calls


def test_makes_the_agent_again_if_it_was_deleted() -> None:
    async def run() -> None:
        fake = FakeSarvam(results(PAGE), agents=[AGENT_NAME])
        client = SarvamSearch("key", httpx2.MockTransport(fake))
        await client.search("one")
        fake.agents.clear()
        assert await client.search("two")
        assert fake.calls.count("POST /v2/agents") == 1

    asyncio.run(run())


def test_removes_an_agent_that_could_not_be_deployed() -> None:
    fake = FakeSarvam(results(PAGE))
    fake.failures["POST /v2/agents/agent-new/deploy"] = lambda: httpx2.Response(500)
    with pytest.raises(SearchError):
        search(fake)
    assert "DELETE /v2/agents/agent-new" in fake.calls


def test_deletes_the_question_afterwards() -> None:
    fake = FakeSarvam(results(PAGE), agents=[AGENT_NAME])
    search(fake)
    assert fake.calls[-1] == "DELETE /v1/conversations/session-1"


def test_a_failed_clean_up_does_not_lose_the_results() -> None:
    def drop() -> httpx2.Response:
        raise httpx2.ConnectError("gone")

    fake = FakeSarvam(results(PAGE), agents=[AGENT_NAME])
    fake.failures["DELETE /v1/conversations/session-1"] = drop
    assert search(fake)[0]


def test_skips_pages_without_text_or_a_web_link_and_limits_the_rest() -> None:
    pages: list[dict[str, Any]] = [
        {**PAGE, "highlights": []},
        {**PAGE, "url": "javascript:alert(1)"},
        *[{**PAGE, "highlights": ["x" * 3000], "published_date": None}] * 9,
    ]
    [found] = search(FakeSarvam(results(*pages), agents=[AGENT_NAME]))
    assert len(found) == MAX_RESULTS
    assert {len(result.text) for result in found} == {MAX_TEXT}
    assert found[0].date is None


@pytest.mark.parametrize(
    ("status", "message"),
    [(401, "API key"), (402, "credits"), (429, "busy"), (500, "not available")],
)
def test_explains_a_refused_search(status: int, message: str) -> None:
    fake = FakeSarvam(agents=[AGENT_NAME])
    fake.failures["POST /v1/responses"] = lambda: httpx2.Response(status, json={"error": "secret"})
    with pytest.raises(SearchError, match=message) as error:
        search(fake)
    assert "secret" not in str(error.value)


@pytest.mark.parametrize(
    ("text", "message"),
    [("Your organisation's balance is exhausted.", "credits"), ("Model failed", "not available")],
)
def test_a_failure_inside_the_stream_is_not_an_empty_search(text: str, message: str) -> None:
    failure = {"type": "error", "errorText": text}
    with pytest.raises(SearchError, match=message):
        search(FakeSarvam(failure, {"type": "finish"}, agents=[AGENT_NAME]))


@pytest.mark.parametrize("events", [[], [results()], [{"type": "tool-output-available"}]])
def test_reports_an_empty_search(events: list[dict[str, Any]]) -> None:
    with pytest.raises(SearchError, match="found nothing"):
        search(FakeSarvam(*events, agents=[AGENT_NAME]))


def test_reports_a_lost_connection() -> None:
    def drop() -> httpx2.Response:
        raise httpx2.ConnectError("gone")

    fake = FakeSarvam(agents=[AGENT_NAME])
    fake.failures["POST /v1/conversations"] = drop
    with pytest.raises(SearchError, match="not available"):
        search(fake)


def test_needs_an_api_key() -> None:
    fake = FakeSarvam()
    with pytest.raises(SearchError, match="not set up"):
        search(fake, api_key="")
    assert fake.calls == []
