"""HTTP API that reads Malayalam text aloud with Piper, on this machine's processor."""

import io
import logging
import threading
import time
import wave
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from typing import Annotated, Literal

from fastapi import FastAPI, Response
from pydantic import BaseModel, StringConstraints

from tts.config import Settings

logger = logging.getLogger("uvicorn.error")

Synthesizer = Callable[[str], bytes]


class SpeakRequest(BaseModel):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2500)]


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"


def load_voice(settings: Settings) -> Synthesizer:
    """Load the voice and return a function that turns text into WAV audio."""
    from piper import PiperVoice

    voice = PiperVoice.load(settings.voice_path)
    # Piper's text analyser keeps global state, so only one text may be read at a time.
    lock = threading.Lock()

    def synthesize(text: str) -> bytes:
        buffer = io.BytesIO()
        with lock, wave.open(buffer, "wb") as audio:
            voice.synthesize_wav(text, audio)
        return buffer.getvalue()

    # The first reading is several times slower, so do it before anyone is waiting.
    synthesize("നമസ്കാരം")
    return synthesize


def create_app(settings: Settings | None = None, voice: Synthesizer | None = None) -> FastAPI:
    config = settings or Settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.synthesize = voice or load_voice(config)
        yield

    app = FastAPI(title="KeralaAgent TTS", version="0.1.0", lifespan=lifespan)

    @app.get("/health")
    async def health() -> HealthResponse:
        return HealthResponse()

    # Not async, so FastAPI runs it in a worker thread and /health keeps answering.
    @app.post("/speak", response_class=Response, responses={200: {"content": {"audio/wav": {}}}})
    def speak(request: SpeakRequest) -> Response:
        """Read Malayalam text aloud as WAV."""
        started = time.perf_counter()
        audio: bytes = app.state.synthesize(request.text)
        # Never log the text: it can contain personal details.
        logger.info("speak ms=%.0f", (time.perf_counter() - started) * 1000)
        return Response(audio, media_type="audio/wav")

    return app


app = create_app()
