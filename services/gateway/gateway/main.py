"""FastAPI application for the KeralaAgent gateway."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Request, Response, UploadFile, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from prometheus_client import CONTENT_TYPE_LATEST, CollectorRegistry, generate_latest
from redis.asyncio import Redis

from gateway.agent import AgentClient, AgentError
from gateway.config import Settings
from gateway.limits import DAY, MINUTE, Limiter, MemoryCounter, RedisCounter
from gateway.observe import ObserveMiddleware, log_to_stdout
from gateway.schemas import (
    AskRequest,
    AskResponse,
    HealthResponse,
    SpeakRequest,
    TranscribeResponse,
)
from gateway.speech import GoogleSpeech, SarvamSpeech, SpeechError, SpeechProvider

STUB_TEXT = "ഇത് ഒരു പരീക്ഷണ മറുപടിയാണ്."  # "This is a test reply."


def choose_speech(config: Settings) -> SpeechProvider | None:
    if key := config.gemini_api_key.get_secret_value().strip():
        return GoogleSpeech(key, config.tts_url)
    if key := config.sarvam_api_key.get_secret_value().strip():
        return SarvamSpeech(key)
    return None


def too_many(wait: int, detail: str) -> HTTPException:
    return HTTPException(
        status.HTTP_429_TOO_MANY_REQUESTS, detail, headers={"Retry-After": str(wait)}
    )


def create_app(
    settings: Settings | None = None,
    speech: SpeechProvider | None = None,
    agent: AgentClient | None = None,
) -> FastAPI:
    config = settings or Settings()
    assistant = agent or AgentClient(config.agent_url)
    speech = speech or choose_speech(config)
    redis = (
        Redis.from_url(config.redis_url, socket_timeout=1, socket_connect_timeout=1)
        if config.redis_url
        else None
    )
    limiter = Limiter(RedisCounter(redis) if redis else MemoryCounter())
    registry = CollectorRegistry()
    log_to_stdout()

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        await assistant.close()
        if speech is not None:
            await speech.close()
        if redis is not None:
            await redis.aclose()

    app = FastAPI(title="KeralaAgent Gateway", version="0.4.0", lifespan=lifespan)
    app.add_middleware(ObserveMiddleware, registry=registry, max_audio_bytes=config.max_audio_bytes)
    # Added last, so that it is outermost and the page can read every error.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=config.cors_origin_list,
        allow_methods=["GET", "POST"],
        allow_headers=["*"],
    )

    @app.exception_handler(AgentError)
    @app.exception_handler(SpeechError)
    async def service_error(_: Request, error: AgentError | SpeechError) -> JSONResponse:
        return JSONResponse({"detail": error.detail}, status_code=error.status_code)

    async def limit_user(request: Request) -> None:
        user = request.client.host if request.client else "unknown"
        if wait := await limiter.seconds_to_wait(user, config.requests_per_minute, MINUTE):
            raise too_many(wait, "Too many requests. Wait a minute and try again.")

    limited = [Depends(limit_user)]

    @app.get("/metrics", include_in_schema=False)
    async def metrics() -> Response:
        return Response(generate_latest(registry), media_type=CONTENT_TYPE_LATEST)

    @app.get("/health")
    async def health() -> HealthResponse:
        return HealthResponse()

    @app.post("/transcribe", dependencies=limited)
    async def transcribe(audio: UploadFile) -> TranscribeResponse:
        """Turn one Malayalam recording into text. The gateway does not store the audio."""
        content_type = audio.content_type or ""
        if not content_type.startswith("audio/"):
            raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "Expected an audio/* file.")
        if not audio.size:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "The audio file is empty.")
        if audio.size > config.max_audio_bytes:
            raise HTTPException(
                status.HTTP_413_CONTENT_TOO_LARGE,
                f"The audio file is larger than {config.max_audio_bytes} bytes.",
            )
        if speech is None:
            return TranscribeResponse(text=STUB_TEXT, language="ml", is_stub=True)
        if wait := await limiter.seconds_to_wait("recordings", config.recordings_per_day, DAY):
            raise too_many(wait, "Today's free recordings are used up. Try again tomorrow.")
        text = await speech.transcribe(await audio.read(), content_type)
        return TranscribeResponse(text=text, language="ml", is_stub=False)

    @app.post("/ask", dependencies=limited)
    async def ask(request: AskRequest) -> AskResponse:
        """Answer one question. Reuse the conversation ID for follow-up questions."""
        return await assistant.ask(request.text, request.conversation_id)

    @app.post(
        "/speak",
        dependencies=limited,
        response_class=Response,
        responses={200: {"content": {"audio/*": {}}}},
    )
    async def speak(request: SpeakRequest) -> Response:
        """Read Malayalam text aloud."""
        if speech is None:
            raise HTTPException(
                status.HTTP_503_SERVICE_UNAVAILABLE, "No speech service is configured."
            )
        audio = await speech.synthesize(request.text)
        return Response(audio.content, media_type=audio.media_type)

    return app


app = create_app()
