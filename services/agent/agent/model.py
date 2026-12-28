"""The language model, with others to fall back on."""

from typing import Any, cast

from langchain_core.language_models import BaseChatModel, LanguageModelInput
from langchain_openai import ChatOpenAI

from agent.config import Settings

# Gemini 3 rejects an earlier tool call that lacks the signature it was sent with, and LangChain
# does not keep signatures. Google documents this value for calls that have none.
NO_SIGNATURE = {"google": {"thought_signature": "skip_thought_signature_validator"}}


class SignedChatOpenAI(ChatOpenAI):
    """An OpenAI-compatible model whose earlier tool calls Gemini accepts."""

    def _get_request_payload(
        self, input_: LanguageModelInput, *, stop: list[str] | None = None, **kwargs: Any
    ) -> dict[str, Any]:
        payload: dict[str, Any] = super()._get_request_payload(input_, stop=stop, **kwargs)
        for message in payload.get("messages", []):
            for call in message.get("tool_calls") or []:
                call["extra_content"] = NO_SIGNATURE
        return payload


def build_model(settings: Settings) -> BaseChatModel:
    kind = SignedChatOpenAI if "googleapis.com" in settings.llm_base_url else ChatOpenAI
    names = settings.llm_model_list
    models = [
        kind(
            base_url=settings.llm_base_url,
            api_key=settings.llm_api_key,
            model=name,
            temperature=0,
            max_completion_tokens=600,
            # When a model is slow or busy, the next one is a better bet than waiting for it.
            timeout=15 if name == names[-1] else 7,
            max_retries=0 if len(names) > 1 else 1,
        )
        for name in names
    ]
    # Has the same bind_tools method, which it applies to every model.
    return cast(BaseChatModel, models[0].with_fallbacks(models[1:]))
