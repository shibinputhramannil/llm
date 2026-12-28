"""Client for the agent service."""

import httpx2
from pydantic import ValidationError

from gateway.schemas import AskResponse


class AgentError(Exception):
    """An agent failure, with an HTTP status and message that are safe to show users."""

    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


class AgentClient:
    def __init__(self, base_url: str, transport: httpx2.AsyncBaseTransport | None = None) -> None:
        self._client = httpx2.AsyncClient(base_url=base_url, timeout=45, transport=transport)

    async def ask(self, text: str, conversation_id: str) -> AskResponse:
        body = {"message": text, "conversation_id": conversation_id}
        try:
            response = await self._client.post("/chat", json=body)
        except httpx2.TimeoutException as error:
            raise AgentError(504, "The assistant took too long to reply.") from error
        except httpx2.HTTPError as error:
            raise AgentError(502, "Could not reach the assistant.") from error
        try:
            if response.status_code == 200:
                return AskResponse.model_validate_json(response.content)
            detail = response.json()["detail"]
        except (ValidationError, ValueError, KeyError, TypeError) as error:
            raise AgentError(502, "The assistant sent an unexpected reply.") from error
        if not isinstance(detail, str):
            detail = "The assistant could not answer. Try again."
        raise AgentError(response.status_code, detail)

    async def close(self) -> None:
        await self._client.aclose()
