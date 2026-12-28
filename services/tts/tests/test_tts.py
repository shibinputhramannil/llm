from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tts.config import Settings
from tts.main import create_app


def read_aloud(text: str) -> bytes:
    return f"wav:{text}".encode()


def test_reads_trimmed_text_as_wav() -> None:
    with TestClient(create_app(voice=read_aloud)) as client:
        response = client.post("/speak", json={"text": " ശരി "})
        assert client.get("/health").json() == {"status": "ok"}
    assert response.headers["content-type"] == "audio/wav"
    assert response.content == "wav:ശരി".encode()


@pytest.mark.parametrize("text", ["", "  ", "x" * 2501])
def test_rejects_bad_text(text: str) -> None:
    with TestClient(create_app(voice=read_aloud)) as client:
        assert client.post("/speak", json={"text": text}).status_code == 422


def test_voice_is_chosen_by_name(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TTS_VOICE", "arjun")
    monkeypatch.setenv("TTS_VOICES_DIR", "somewhere")
    assert Settings().voice_path == Path("somewhere/ml_IN-arjun-medium.onnx")
