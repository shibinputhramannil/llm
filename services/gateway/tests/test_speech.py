import base64
import json
from collections.abc import Callable

import httpx2
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from gateway.config import Settings
from gateway.main import choose_speech, create_app
from gateway.speech import GoogleSpeech, SarvamSpeech

Handler = Callable[[httpx2.Request], httpx2.Response]
AUDIO = {"audio": ("recording", b"voice-bytes", "audio/webm;codecs=opus")}


def make_client(handler: Handler) -> TestClient:
    speech = SarvamSpeech("test-key", transport=httpx2.MockTransport(handler))
    return TestClient(create_app(Settings(), speech))


def test_transcribe_sends_recording_and_returns_transcript() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        body = request.read()
        assert str(request.url) == "https://api.sarvam.ai/speech-to-text"
        assert request.headers["api-subscription-key"] == "test-key"
        assert b"voice-bytes" in body
        assert b"Content-Type: audio/webm\r\n" in body
        assert b"saaras:v4" in body and b"ml-IN" in body
        return httpx2.Response(200, json={"transcript": " നമസ്കാരം ", "language_code": "ml-IN"})

    response = make_client(handler).post("/transcribe", files=AUDIO)
    assert response.status_code == 200
    assert response.json() == {"text": "നമസ്കാരം", "language": "ml", "is_stub": False}


def test_speak_returns_decoded_mp3() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        body = json.loads(request.read())
        assert request.url.path == "/text-to-speech"
        assert (body["text"], body["language_code"]) == ("നമസ്കാരം", "ml-IN")
        assert body["output_audio_codec"] == "mp3"
        return httpx2.Response(200, json={"audios": [base64.b64encode(b"mp3").decode()]})

    response = make_client(handler).post("/speak", json={"text": " നമസ്കാരം "})
    assert response.status_code == 200
    assert response.headers["content-type"] == "audio/mpeg"
    assert response.content == b"mp3"


@pytest.mark.parametrize("text", ["", "   ", "x" * 2501])
def test_speak_rejects_bad_text_without_calling_provider(text: str) -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        raise AssertionError("provider must not be called")

    assert make_client(handler).post("/speak", json={"text": text}).status_code == 422


@pytest.mark.parametrize(
    ("upstream", "expected", "message"),
    [
        (400, 422, "30 seconds"),
        (402, 503, "credits"),
        (403, 503, "API key"),
        (429, 429, "busy"),
        (500, 502, "failed"),
    ],
)
def test_provider_errors_are_translated(upstream: int, expected: int, message: str) -> None:
    client = make_client(lambda _: httpx2.Response(upstream, json={"error": {"message": "secret"}}))
    response = client.post("/transcribe", files=AUDIO)
    assert response.status_code == expected
    assert message in response.json()["detail"]
    assert "secret" not in response.text


@pytest.mark.parametrize(
    ("error", "expected"),
    [(httpx2.ReadTimeout("slow"), 504), (httpx2.ConnectError("down"), 502)],
)
def test_network_failures_are_translated(error: Exception, expected: int) -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        raise error

    assert make_client(handler).post("/transcribe", files=AUDIO).status_code == expected


@pytest.mark.parametrize("body", [b"not json", b"[]", b"{}", b'{"audios": ["***"]}'])
def test_malformed_replies_become_502(body: bytes) -> None:
    client = make_client(lambda _: httpx2.Response(200, content=body))
    assert client.post("/transcribe", files=AUDIO).status_code == 502
    assert client.post("/speak", json={"text": "ശരി"}).status_code == 502


def google_client(handler: Handler) -> TestClient:
    speech = GoogleSpeech("test-key", "http://tts.test", transport=httpx2.MockTransport(handler))
    return TestClient(create_app(Settings(), speech))


def google_reply(text: str) -> httpx2.Response:
    steps = [{"type": "model_output", "content": [{"type": "text", "text": text}]}]
    return httpx2.Response(200, json={"steps": steps})


def test_google_transcribes_without_storing_the_recording() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        body = json.loads(request.read())
        assert request.url.host == "generativelanguage.googleapis.com"
        assert request.headers["x-goog-api-key"] == "test-key"
        assert (body["model"], body["store"]) == ("gemini-transcribe-1", False)
        [recording] = body["input"]
        assert base64.b64decode(recording["data"]) == b"voice-bytes"
        assert recording["mime_type"] == "audio/webm"
        return google_reply(" நാളை മഴ പെയ്യുമോ? ")

    response = google_client(handler).post("/transcribe", files=AUDIO)
    assert response.json()["text"] == "നാളെ മഴ പെയ്യുമോ?"  # The first word came in Tamil letters.


def test_silence_gives_empty_text() -> None:
    client = google_client(lambda _: httpx2.Response(200, json={"steps": []}))
    assert client.post("/transcribe", files=AUDIO).json()["text"] == ""


def test_speaks_with_the_local_voice_and_keeps_the_key_from_it() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        assert str(request.url) == "http://tts.test/speak"
        assert "x-goog-api-key" not in request.headers
        assert json.loads(request.read()) == {"text": "ശരി"}
        return httpx2.Response(200, content=b"wav")

    response = google_client(handler).post("/speak", json={"text": "ശരി"})
    assert (response.headers["content-type"], response.content) == ("audio/wav", b"wav")


@pytest.mark.parametrize("body", [b"not json", b"{}", b'{"steps": [1]}'])
def test_malformed_google_replies_become_502(body: bytes) -> None:
    client = google_client(lambda _: httpx2.Response(200, content=body))
    assert client.post("/transcribe", files=AUDIO).status_code == 502


def test_google_is_preferred_and_no_key_means_stub_mode() -> None:
    key, none = SecretStr("key"), SecretStr("")
    google = Settings(gemini_api_key=key, sarvam_api_key=key)
    assert isinstance(choose_speech(google), GoogleSpeech)
    sarvam = Settings(gemini_api_key=none, sarvam_api_key=key)
    assert isinstance(choose_speech(sarvam), SarvamSpeech)
    assert choose_speech(Settings(gemini_api_key=none, sarvam_api_key=none)) is None
