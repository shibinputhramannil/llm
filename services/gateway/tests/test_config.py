import pytest
from pydantic import ValidationError

from gateway.config import Settings


def test_reads_environment_and_splits_origins(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GATEWAY_CORS_ORIGINS", "http://a.test, http://b.test,")
    monkeypatch.setenv("GATEWAY_MAX_AUDIO_BYTES", "42")
    settings = Settings()
    assert settings.cors_origin_list == ["http://a.test", "http://b.test"]
    assert settings.max_audio_bytes == 42


def test_rejects_non_positive_size_limit() -> None:
    with pytest.raises(ValidationError):
        Settings(max_audio_bytes=0)


def test_default_origins_cover_both_local_addresses(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GATEWAY_CORS_ORIGINS", raising=False)
    assert Settings().cors_origin_list == ["http://localhost:3000", "http://127.0.0.1:3000"]


def test_reads_api_key_without_exposing_it(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SARVAM_API_KEY", "top-secret")
    settings = Settings()
    assert settings.sarvam_api_key.get_secret_value() == "top-secret"
    assert "top-secret" not in repr(settings)
