"""Request and response models for the gateway API."""

from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, StringConstraints

Day = date


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"


class TranscribeResponse(BaseModel):
    # Empty when no speech was recognised.
    text: str
    language: str
    # True when no speech provider is configured, so clients never mistake the text for real output.
    is_stub: bool


class AskRequest(BaseModel):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
    conversation_id: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9-]{8,64}$")]


class Source(BaseModel):
    name: str
    url: str
    # When it was published or measured, if known.
    date: Day | None = None


class AskResponse(BaseModel):
    reply: str
    # What the reply is based on. Empty for small talk, sums and questions back to the user.
    sources: list[Source]


class SpeakRequest(BaseModel):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2500)]
