"""Gateway settings, read from environment variables."""

from pydantic import Field, PositiveInt, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="GATEWAY_", populate_by_name=True)

    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"
    max_audio_bytes: PositiveInt = 10 * 1024 * 1024
    agent_url: str = "http://localhost:8002"
    tts_url: str = "http://localhost:8006"
    # Google is used if its key is set, otherwise Sarvam. Without either key the gateway runs in
    # stub mode and sends nothing to a provider.
    gemini_api_key: SecretStr = Field(default=SecretStr(""), validation_alias="GEMINI_API_KEY")
    sarvam_api_key: SecretStr = Field(default=SecretStr(""), validation_alias="SARVAM_API_KEY")

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]
