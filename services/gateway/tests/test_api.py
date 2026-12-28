import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from gateway.config import Settings
from gateway.main import STUB_TEXT, create_app

ORIGIN = "http://web.test"
MAX_BYTES = 16


@pytest.fixture
def client() -> TestClient:
    settings = Settings(
        cors_origins=ORIGIN, max_audio_bytes=MAX_BYTES, sarvam_api_key=SecretStr("")
    )
    return TestClient(create_app(settings))


def test_health(client: TestClient) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


@pytest.mark.parametrize("content_type", ["audio/webm;codecs=opus", "audio/mp4"])
def test_transcribe_returns_labelled_stub(client: TestClient, content_type: str) -> None:
    files = {"audio": ("recording", b"x" * MAX_BYTES, content_type)}
    response = client.post("/transcribe", files=files)
    assert response.status_code == 200
    assert response.json() == {"text": STUB_TEXT, "language": "ml", "is_stub": True}


@pytest.mark.parametrize(
    ("body", "content_type", "expected"),
    [
        (b"hello", "text/plain", 415),
        (b"", "audio/webm", 400),
        (b"x" * (MAX_BYTES + 1), "audio/webm", 413),
    ],
)
def test_transcribe_rejects_bad_uploads(
    client: TestClient, body: bytes, content_type: str, expected: int
) -> None:
    response = client.post("/transcribe", files={"audio": ("recording", body, content_type)})
    assert response.status_code == expected
    assert response.json()["detail"]


def test_transcribe_requires_audio_field(client: TestClient) -> None:
    assert client.post("/transcribe").status_code == 422


@pytest.mark.parametrize(("origin", "allowed"), [(ORIGIN, ORIGIN), ("http://evil.test", None)])
def test_cors_only_allows_configured_origins(
    client: TestClient, origin: str, allowed: str | None
) -> None:
    response = client.get("/health", headers={"Origin": origin})
    assert response.headers.get("access-control-allow-origin") == allowed


def test_speak_is_unavailable_in_stub_mode(client: TestClient) -> None:
    assert client.post("/speak", json={"text": "ശരി"}).status_code == 503
