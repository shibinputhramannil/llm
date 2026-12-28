"""Web search through Sarvam's Managed Agents.

Sarvam offers web search only as a tool that one of its own agents can use. This client keeps
one small agent in the Sarvam account whose only job is to run a search. It reads the raw
results from the event stream and stops there, without waiting for that agent's own answer.
"""

import asyncio
import json
import re
import uuid
from typing import Any
from urllib.parse import urlsplit

import httpx2
from pydantic import BaseModel

BASE_URL = "https://chat.sarvamclaw.sarvam.ai"
# Change the version when AGENT_SETTINGS or AGENT_INSTRUCTIONS change.
AGENT_NAME = "voice-assistant-web-search-v1"
AGENT_INSTRUCTIONS = (
    "Call web_search exactly once, with the user's message as the query, unchanged. "
    "Then reply with the single word: done"
)
AGENT_SETTINGS = {
    "version": 1,
    "model": "deepseekv4.1-flash-1017",
    "builtin_tools": {
        "web_search": True,
        "sandbox": False,
        "code_mode": False,
        "todo": False,
        "schedules": False,
        "clarify": False,
        "subagents": False,
    },
    "limits": {"max_turns": 1, "max_tool_calls_per_turn": 1},
}
UNAVAILABLE = "Web search is not available right now."
ERRORS = {
    401: "Web search rejected the API key.",
    402: "The web search account has run out of credits.",
    403: "Web search rejected the API key.",
    429: "Web search is busy. Try again shortly.",
}
TOTAL_SECONDS = 15
MAX_RESULTS = 8
# Long enough for nearly every result: the fact asked about is often near the end.
MAX_TEXT = 2500


class SearchError(Exception):
    """A search failure whose message is written for the calling model."""


class Result(BaseModel):
    id: str
    name: str
    title: str
    url: str
    # When the page was published, if known.
    date: str | None
    text: str


def parse_results(output: Any) -> list[Result]:
    found = output.get("results") if isinstance(output, dict) else None
    results = []
    for item in found or []:
        url = str(item.get("url") or "")
        text = re.sub(r"\s+", " ", " ".join(item.get("highlights") or [])).strip()
        if not item.get("cite_id") or not text or urlsplit(url).scheme not in ("http", "https"):
            continue
        results.append(
            Result(
                id=item["cite_id"],
                name=(urlsplit(url).hostname or "").removeprefix("www."),
                title=item.get("title") or "",
                url=url,
                date=(item.get("published_date") or "")[:10] or None,
                text=text[:MAX_TEXT],
            )
        )
    return results[:MAX_RESULTS]


class SarvamSearch:
    def __init__(self, api_key: str, transport: httpx2.AsyncBaseTransport | None = None) -> None:
        self._configured = bool(api_key)
        self._client = httpx2.AsyncClient(
            base_url=BASE_URL,
            headers={"Authorization": f"Bearer {api_key}", "X-Panja-Origin": "managed_agents"},
            timeout=httpx2.Timeout(TOTAL_SECONDS, connect=4),
            transport=transport,
        )
        self._agent_id: str | None = None
        self._lock = asyncio.Lock()
        self._cleanups: set[asyncio.Task[None]] = set()

    async def search(self, query: str) -> list[Result]:
        if not self._configured:
            raise SearchError("Web search is not set up.")
        try:
            async with asyncio.timeout(TOTAL_SECONDS):
                results = await self._run(query)
        except TimeoutError as error:
            raise SearchError("The web search took too long.") from error
        except (httpx2.HTTPError, KeyError, ValueError) as error:
            raise SearchError(UNAVAILABLE) from error
        if not results:
            raise SearchError("The search found nothing. Try different words.")
        return results

    async def _run(self, query: str) -> list[Result]:
        response = await self._client.post(
            "/v1/conversations", json={"agentId": await self._agent()}
        )
        if response.status_code == 404:
            # The agent was deleted from the Sarvam account, so make it again.
            self._agent_id = None
            response = await self._client.post(
                "/v1/conversations", json={"agentId": await self._agent()}
            )
        session_id = self._body(response)["id"]
        try:
            return await self._stream(session_id, query)
        finally:
            # Do not leave the user's questions in the Sarvam account, or make them wait for it.
            cleanup = asyncio.create_task(self._delete_session(session_id))
            self._cleanups.add(cleanup)
            cleanup.add_done_callback(self._cleanups.discard)

    async def _stream(self, session_id: str, query: str) -> list[Result]:
        body = {
            "id": session_id,
            "agentId": self._agent_id,
            "message": {
                "id": str(uuid.uuid4()),
                "role": "user",
                "parts": [{"type": "text", "text": query}],
            },
        }
        async with self._client.stream("POST", "/v1/responses", json=body) as response:
            if response.status_code >= 300:
                await response.aread()
                self._body(response)
            async for line in response.aiter_lines():
                if not line.startswith("data: {"):
                    continue
                event = json.loads(line.removeprefix("data: "))
                if event.get("type") == "tool-output-available":
                    return parse_results(event.get("output"))
                if event.get("type") == "error":
                    # Sent with status 200, so without this a failure looks like an empty search.
                    out_of_credits = "balance" in str(event.get("errorText")).lower()
                    raise SearchError(ERRORS[402] if out_of_credits else UNAVAILABLE)
        return []

    async def _agent(self) -> str:
        async with self._lock:
            if self._agent_id is None:
                self._agent_id = await self._find_agent() or await self._create_agent()
            return self._agent_id

    async def _find_agent(self) -> str | None:
        body = self._body(await self._client.get("/v2/agents", params={"limit": 100}))
        return next((a["id"] for a in body["data"] if a.get("name") == AGENT_NAME), None)

    async def _create_agent(self) -> str:
        definition = {
            "name": AGENT_NAME,
            "instructions": AGENT_INSTRUCTIONS,
            "settings": AGENT_SETTINGS,
        }
        agent_id = str(self._body(await self._client.post("/v2/agents", json=definition))["id"])
        path = f"/v2/agents/{agent_id}"
        try:
            self._body(await self._client.post(f"{path}/versions", json={"note": "Web search"}))
            self._body(await self._client.post(f"{path}/deploy", json={"version": 1}))
        except (SearchError, httpx2.HTTPError):
            # A half-made agent would be found and reused next time, but could not run.
            await self._client.delete(path)
            raise
        return agent_id

    async def _delete_session(self, session_id: str) -> None:
        try:
            await self._client.delete(f"/v1/conversations/{session_id}")
        except httpx2.HTTPError:
            pass

    @staticmethod
    def _body(response: httpx2.Response) -> dict[str, Any]:
        if response.status_code >= 300:
            raise SearchError(ERRORS.get(response.status_code, UNAVAILABLE))
        body = response.json()
        if not isinstance(body, dict):
            raise ValueError("expected an object")
        return body
