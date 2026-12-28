"""Agent settings, read from environment variables."""

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="AGENT_", populate_by_name=True)

    # Any OpenAI-compatible server works here, including vLLM.
    llm_base_url: str = "https://generativelanguage.googleapis.com/v1beta/openai/"
    llm_api_key: SecretStr = SecretStr("")
    # Tried in this order. Each model has its own free daily limit, and is sometimes overloaded.
    llm_models: str = "gemini-3.5-flash-lite,gemma-4-26b-a4b-it,gemini-3.1-flash-lite"
    weather_mcp_url: str = "http://localhost:8001/mcp"
    prices_mcp_url: str = "http://localhost:8003/mcp"
    search_mcp_url: str = "http://localhost:8004/mcp"
    seasafety_mcp_url: str = "http://localhost:8005/mcp"

    @property
    def llm_model_list(self) -> list[str]:
        return [name.strip() for name in self.llm_models.split(",") if name.strip()]
