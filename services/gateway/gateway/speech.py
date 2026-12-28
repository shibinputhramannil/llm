"""Speech providers. Add a class with the same methods to swap in a self-hosted model."""

import base64
import binascii
import logging
import time
from typing import Any, NamedTuple, Protocol

import httpx2

logger = logging.getLogger("uvicorn.error")

GOOGLE_URL = "https://generativelanguage.googleapis.com/v1beta"
GOOGLE_ASR_MODEL = "gemini-transcribe-1"
SARVAM_URL = "https://api.sarvam.ai"
ASR_MODEL = "saaras:v4"
TTS_MODEL = "bulbul:v4-flash"
TTS_VOICE = "anagha_ml_companion"
LANGUAGE = "ml-IN"
# Google sometimes writes a Malayalam word in Tamil letters. The two Unicode blocks have the same
# layout, so shifting the letters gives the word in Malayalam, apart from two letters.
TAMIL_TO_MALAYALAM = {code: code + 0x180 for code in range(0x0B80, 0x0C00)} | {
    0x0BA9: "ന",
    0x0BC8: "െ",
}


class SpeechError(Exception):
    """A provider failure, with an HTTP status and message that are safe to show users."""

    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


class Audio(NamedTuple):
    content: bytes
    media_type: str


class SpeechProvider(Protocol):
    async def transcribe(self, audio: bytes, content_type: str) -> str: ...

    async def synthesize(self, text: str) -> Audio: ...

    async def close(self) -> None: ...


ERRORS = {
    400: (422, "The speech service could not process this. Recordings must be under 30 seconds."),
    401: (503, "The speech service rejected the API key."),
    402: (503, "The speech service has run out of credits."),
    403: (503, "The speech service rejected the API key."),
    422: (422, "The speech service could not process this. Recordings must be under 30 seconds."),
    429: (429, "The speech service is busy. Wait a moment and try again."),
}
UNEXPECTED = "The speech service sent an unexpected reply."


async def post(client: httpx2.AsyncClient, path: str, **kwargs: Any) -> httpx2.Response:
    """Send one request, and turn every kind of failure into a SpeechError."""
    started = time.perf_counter()
    host = client.base_url.host
    try:
        response = await client.post(path, **kwargs)
    except httpx2.TimeoutException as error:
        raise SpeechError(504, "The speech service took too long to reply.") from error
    except httpx2.HTTPError as error:
        logger.warning("%s %s failed: %s", host, path, type(error).__name__)
        raise SpeechError(502, "Could not reach the speech service.") from error
    elapsed_ms = (time.perf_counter() - started) * 1000
    # Never log the body: it can contain what the user said.
    logger.info("%s %s status=%d ms=%.0f", host, path, response.status_code, elapsed_ms)
    if response.status_code != 200:
        raise SpeechError(
            *ERRORS.get(response.status_code, (502, "The speech service failed. Try again."))
        )
    return response


def json_object(response: httpx2.Response) -> dict[str, Any]:
    try:
        body = response.json()
    except ValueError:
        body = None
    if not isinstance(body, dict):
        raise SpeechError(502, UNEXPECTED)
    return body


class GoogleSpeech:
    """Google's free speech-to-text, and the voice service in services/tts."""

    def __init__(
        self, api_key: str, tts_url: str, transport: httpx2.AsyncBaseTransport | None = None
    ) -> None:
        self._google = httpx2.AsyncClient(
            base_url=GOOGLE_URL,
            headers={"x-goog-api-key": api_key},
            timeout=20,
            transport=transport,
        )
        self._tts = httpx2.AsyncClient(base_url=tts_url, timeout=30, transport=transport)

    async def transcribe(self, audio: bytes, content_type: str) -> str:
        recording = {
            "type": "audio",
            "data": base64.b64encode(audio).decode(),
            "mime_type": content_type.split(";")[0].strip(),
        }
        request = {
            "model": GOOGLE_ASR_MODEL,
            "input": [recording],
            "generation_config": {"transcription_config": {"language_codes": [LANGUAGE]}},
            # Do not keep the recording in the Google account's history.
            "store": False,
        }
        body = json_object(await post(self._google, "/interactions", json=request))
        try:
            parts = [part for step in body["steps"] for part in step.get("content", [])]
            text = "".join(part["text"] for part in parts if part.get("type") == "text")
        except (KeyError, TypeError, AttributeError) as error:
            raise SpeechError(502, UNEXPECTED) from error
        return text.translate(TAMIL_TO_MALAYALAM).strip()

    async def synthesize(self, text: str) -> Audio:
        response = await post(self._tts, "/speak", json={"text": text})
        return Audio(response.content, "audio/wav")

    async def close(self) -> None:
        await self._google.aclose()
        await self._tts.aclose()


class SarvamSpeech:
    """Sarvam AI's hosted Malayalam speech-to-text and text-to-speech."""

    def __init__(self, api_key: str, transport: httpx2.AsyncBaseTransport | None = None) -> None:
        self._client = httpx2.AsyncClient(
            base_url=SARVAM_URL,
            headers={"api-subscription-key": api_key},
            timeout=20,
            transport=transport,
        )

    async def transcribe(self, audio: bytes, content_type: str) -> str:
        # Browsers send "audio/webm;codecs=opus"; the provider only needs the base type.
        base_type = content_type.split(";")[0].strip()
        response = await post(
            self._client,
            "/speech-to-text",
            files={"file": ("recording", audio, base_type)},
            data={"model": ASR_MODEL, "mode": "transcribe", "language_code": LANGUAGE},
        )
        transcript = json_object(response).get("transcript")
        if not isinstance(transcript, str):
            raise SpeechError(502, UNEXPECTED)
        return transcript.strip()

    async def synthesize(self, text: str) -> Audio:
        response = await post(
            self._client,
            "/text-to-speech",
            json={
                "text": text,
                "language_code": LANGUAGE,
                "model": TTS_MODEL,
                "speaker": TTS_VOICE,
                "output_audio_codec": "mp3",
            },
        )
        try:
            mp3 = base64.b64decode(json_object(response)["audios"][0], validate=True)
        except (KeyError, IndexError, TypeError, binascii.Error) as error:
            raise SpeechError(502, UNEXPECTED) from error
        return Audio(mp3, "audio/mpeg")

    async def close(self) -> None:
        await self._client.aclose()
