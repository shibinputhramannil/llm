"""Text-to-speech settings, read from environment variables."""

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="TTS_")

    # "meera" is a female voice and "arjun" a male one.
    voice: str = "meera"
    voices_dir: Path = Path("voices")

    @property
    def voice_path(self) -> Path:
        return self.voices_dir / f"ml_IN-{self.voice}-medium.onnx"
