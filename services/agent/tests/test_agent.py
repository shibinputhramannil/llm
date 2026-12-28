import asyncio
import json
from collections.abc import Sequence
from datetime import date, datetime
from typing import Any

import httpx2
import openai
import pytest
from fastapi.testclient import TestClient
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.tools import tool
from pydantic import Field

from agent.graph import (
    IST,
    MAX_MODEL_CALLS,
    MAX_PARALLEL_LOOKUPS,
    UNCONFIRMED,
    Answer,
    Graph,
    Source,
    answer,
    build_graph,
    read_reply,
    recent_messages,
)
from agent.main import create_app
from agent.prompt import build_system_prompt

NOW = datetime(2026, 12, 25, 18, 5, tzinfo=IST)
CONVERSATION = "conversation-1"


class ScriptedModel(BaseChatModel):
    """Returns prepared replies and records what it was sent."""

    # AIMessage or Exception; typed as Any so that pydantic does not try to convert them.
    replies: list[Any]
    seen: list[list[BaseMessage]] = Field(default_factory=list)
    offers: list[tuple[str, set[str]]] = Field(default_factory=list)

    @property
    def _llm_type(self) -> str:
        return "scripted"

    def bind_tools(self, tools: Sequence[Any], **kwargs: Any) -> Any:
        names = {getattr(item, "name", None) or item.__name__ for item in tools}
        return self.bind(offer=(kwargs["tool_choice"], names))

    def _generate(self, messages: list[BaseMessage], *args: Any, **kwargs: Any) -> ChatResult:
        self.seen.append(messages)
        self.offers.append(kwargs["offer"])
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        # A copy, because the graph gives each message its own id.
        return ChatResult(generations=[ChatGeneration(message=reply.model_copy(deep=True))])


def result(**content: Any) -> tuple[str, dict[str, Any]]:
    """The form in which the MCP adapter returns a tool's result."""
    return json.dumps(content), {"structured_content": content}


@tool(response_format="content_and_artifact")
async def get_chicken_price() -> tuple[str, dict[str, Any]]:
    """Chicken price."""
    site = {"id": "kc", "name": "Kerala Chicken", "url": "https://chicken.example/", "date": None}
    return result(by_district={"Kozhikode": 131}, sources=[site])


@tool(response_format="content_and_artifact")
async def web_search(query: str) -> tuple[str, dict[str, Any]]:
    """Search."""
    if query == "down":
        raise ValueError("Web search is not available right now.")
    pages = [
        {
            "id": "ab12",
            "name": f"{name}.example",
            "url": f"https://{name}.example/{query}",
            "date": day,
            "text": text,
        }
        for name, day, text in (
            ("news", "2026-12-23", "Sardine is ₹300 per kg"),
            ("blog", "not a date", "Sardine is tasty"),
        )
    ]
    return result(sources=pages)


def call(name: str, **args: Any) -> AIMessage:
    return AIMessage("", tool_calls=[{"name": name, "args": args, "id": f"call-{name}"}])


def small_talk(reply: str) -> AIMessage:
    return call("ReplyWithoutFacts", reply=reply)


def from_results(reply: str, *source_ids: str) -> AIMessage:
    return AIMessage(f"{reply}\n\nSOURCES: {', '.join(source_ids) or 'none'}")


def make_graph(*replies: AIMessage | Exception) -> tuple[Graph, ScriptedModel]:
    model = ScriptedModel(replies=list(replies))
    return build_graph(model, [get_chicken_price, web_search], now=lambda: NOW), model


def ask(*replies: AIMessage | Exception, message: str = "ചോദ്യം") -> tuple[Answer, ScriptedModel]:
    graph, model = make_graph(*replies)
    return asyncio.run(answer(graph, message, CONVERSATION)), model


def tool_text(model: ScriptedModel) -> str:
    """The last tool result that the model was sent."""
    message = model.seen[-1][-1]
    assert isinstance(message, ToolMessage)
    return str(message.content)


def test_answers_from_a_lookup_and_links_only_the_source_it_used() -> None:
    reply = from_results("മത്തിക്ക് 300 രൂപ.", "S1")
    given, _ = ask(call("web_search", query="sardine"), reply)
    assert given.reply == "മത്തിക്ക് 300 രൂപ."
    [source] = given.sources
    assert (source.name, source.url) == ("news.example", "https://news.example/sardine")
    assert source.date == date(2026, 12, 23)


def test_model_must_look_something_up_before_it_can_state_facts() -> None:
    _, model = ask(call("get_chicken_price"), from_results("131 രൂപ.", "S1"))
    lookups = {"get_chicken_price", "web_search", "calculate"}
    assert model.offers == [("required", lookups | {"ReplyWithoutFacts"}), ("auto", lookups)]


def test_small_talk_needs_no_source() -> None:
    given, _ = ask(small_talk(" നമസ്കാരം!\n\n1. വില "))
    assert given == Answer(reply="നമസ്കാരം! 1. വില", sources=[])


def test_a_made_up_figure_is_sent_back_and_corrected() -> None:
    given, model = ask(
        call("get_chicken_price"), from_results("145 രൂപ.", "S1"), from_results("131 രൂപ.", "S1")
    )
    assert given.reply == "131 രൂപ."
    assert "not in any result: 145" in model.seen[-1][-1].text


def test_a_figure_that_stays_unsupported_is_never_spoken() -> None:
    given, _ = ask(call("web_search", query="q"), *[from_results("145 രൂപ.", "S1")] * 2)
    assert given.reply.startswith(UNCONFIRMED)
    assert "145" not in given.reply
    assert [source.name for source in given.sources] == ["news.example", "blog.example"]


def test_a_made_up_figure_in_small_talk_is_also_caught() -> None:
    given, _ = ask(*[small_talk("സ്വർണ്ണത്തിന് 7,000 രൂപ.")] * 2)
    assert given == Answer(reply=UNCONFIRMED, sources=[])


def test_accepts_figures_from_the_question_and_from_a_sum() -> None:
    given, model = ask(
        call("calculate", expression="25 * 40"),
        from_results("25 കിലോയ്ക്ക് 1,000 രൂപ."),
        message="കിലോയ്ക്ക് 40 രൂപയെങ്കിൽ 25 കിലോയ്ക്ക് എത്ര?",
    )
    assert given.reply == "25 കിലോയ്ക്ക് 1,000 രൂപ."
    assert tool_text(model) == "25 * 40 = 1000"


def test_tells_the_model_how_old_a_page_is_but_not_its_link() -> None:
    _, model = ask(call("web_search", query="q"), from_results("300 രൂപ.", "S1"))
    first, second = json.loads(tool_text(model))["sources"]
    assert (first["id"], first["date"], first["days_old"]) == ("S1", "2026-12-23", 2)
    assert second["id"] == "S2" and "date" not in second
    assert "https://" not in tool_text(model)


def test_ids_stay_unique_across_searches() -> None:
    given, _ = ask(
        call("web_search", query="one"),
        call("web_search", query="two"),
        from_results("300 രൂപ.", "S3", "S3", "S9"),
    )
    assert [source.url for source in given.sources] == ["https://news.example/two"]


def test_failed_lookup_is_explained_to_the_model_and_not_credited() -> None:
    given, model = ask(call("web_search", query="down"), from_results("കണ്ടെത്താനായില്ല."))
    assert given == Answer(reply="കണ്ടെത്താനായില്ല.", sources=[])
    assert "not available right now" in tool_text(model)


def test_can_look_something_up_to_correct_a_figure() -> None:
    given, _ = ask(
        call("web_search", query="q"),
        from_results("131 രൂപ.", "S1"),
        call("get_chicken_price"),
        from_results("131 രൂപ.", "S3"),
    )
    assert given.reply == "131 രൂപ."
    assert [source.name for source in given.sources] == ["Kerala Chicken"]


@pytest.mark.parametrize("slip", ["mentioned", "வேளாண்", "अधिकारी"])
def test_a_word_from_another_language_is_sent_back_once(slip: str) -> None:
    looked_up, slipped = call("web_search", query="q"), from_results(f"വില {slip} 300 രൂപ.", "S1")
    given, model = ask(looked_up, slipped, from_results("വില 300 രൂപ.", "S1"))
    assert given.reply == "വില 300 രൂപ."
    assert slip in model.seen[-1][-1].text
    assert ask(looked_up, slipped, slipped)[0].reply == f"വില {slip} 300 രൂപ."


def test_names_in_english_letters_and_translations_are_fine() -> None:
    reply = "INCOIS, PE 355130, pmkisan.gov.in എന്നിവ നോക്കുക."
    question = "PE 355130"
    given, _ = ask(call("web_search", query="q"), from_results(reply, "S1"), message=question)
    assert given.reply == reply
    assert ask(small_talk("വെള്ളം എന്നാൽ water"))[0].reply == "വെള്ളം എന്നാൽ water"


def test_keeps_a_true_reply_when_its_rewrite_adds_a_made_up_figure() -> None:
    given, _ = ask(
        call("web_search", query="q"),
        from_results("വില mentioned 300 രൂപ.", "S1"),
        from_results("വില 450 രൂപ.", "S1"),
    )
    assert given.reply == "വില mentioned 300 രൂപ."


@pytest.mark.parametrize(
    ("written", "spoken"),
    [("131.0 രൂപ.", "131 രൂപ."), ("131.0.", "131."), ("131.05", "131.05"), ("1.0.3", "1.0.3")],
)
def test_zero_decimals_are_not_read_aloud(written: str, spoken: str) -> None:
    message = from_results(written, "S1")
    assert read_reply(message, {}).reply == spoken


def test_must_reply_after_enough_lookups() -> None:
    lookups = [call("get_chicken_price")] * (MAX_MODEL_CALLS - 1)
    given, model = ask(*lookups, from_results("131 രൂപ.", "S1"))
    assert given.reply == "131 രൂപ."
    assert [choice for choice, _ in model.offers] == ["required", "auto", "auto", "auto", "none"]


def test_repeated_and_excessive_lookups_are_dropped() -> None:
    calls = [
        {"name": "web_search", "args": {"query": q}, "id": q + n} for q in "abcdefgh" for n in "12"
    ]
    given, model = ask(AIMessage("", tool_calls=calls), from_results("300 രൂപ.", "S1"))
    assert given.reply == "300 രൂപ."
    results = [message for message in model.seen[-1] if isinstance(message, ToolMessage)]
    assert len(results) == MAX_PARALLEL_LOOKUPS


def test_lists_each_website_once() -> None:
    searches = [call("web_search", query="one"), call("web_search", query="two")]
    given, _ = ask(*searches, from_results("300 രൂപ.", "S1", "S3", "S2"))
    assert [source.name for source in given.sources] == ["news.example", "blog.example"]


def test_shows_the_top_results_if_the_model_forgets_to_name_its_sources() -> None:
    given, _ = ask(call("web_search", query="q"), AIMessage("300 രൂപ."))
    assert [source.name for source in given.sources] == ["news.example", "blog.example"]


def test_follow_up_keeps_the_conversation_but_not_old_results() -> None:
    graph, model = make_graph(
        call("get_chicken_price"), from_results("131 രൂപ.", "S1"), small_talk("അതെ, 131 രൂപ.")
    )

    async def run() -> Answer:
        await answer(graph, "വില?", CONVERSATION)
        return await answer(graph, "ഉറപ്പാണോ?", CONVERSATION)

    assert asyncio.run(run()) == Answer(reply="അതെ, 131 രൂപ.", sources=[])
    assert [message.text for message in model.seen[-1][1:]] == ["വില?", "131 രൂപ.", "ഉറപ്പാണോ?"]


def test_conversations_are_separate() -> None:
    graph, model = make_graph(small_talk("ഒന്ന്"), small_talk("രണ്ട്"))

    async def run() -> None:
        await answer(graph, "ആദ്യം", "conversation-1")
        await answer(graph, "പിന്നെ", "conversation-2")

    asyncio.run(run())
    assert [type(message) for message in model.seen[-1]] == [SystemMessage, HumanMessage]


@pytest.mark.parametrize(
    "reply", [AIMessage(""), AIMessage("SOURCES: none"), call("Unknown"), call("ReplyWithoutFacts")]
)
def test_unusable_replies_are_not_spoken(reply: AIMessage) -> None:
    given, _ = ask(reply, reply)
    assert given.reply == UNCONFIRMED


def test_plain_text_is_checked_too() -> None:
    assert ask(AIMessage("ശരി"))[0].reply == "ശരി"
    assert ask(*[AIMessage("145 രൂപ")] * 2)[0].reply == UNCONFIRMED


def test_history_is_trimmed_to_a_user_turn() -> None:
    turns = [m for i in range(10) for m in (HumanMessage(str(i)), call("get_chicken_price"))]
    trimmed = recent_messages([*turns, HumanMessage("last")])
    assert isinstance(trimmed[0], HumanMessage)
    assert len(trimmed) <= 16
    assert trimmed[-1].content == "last"


def test_prompt_lists_dates_and_the_time() -> None:
    prompt = build_system_prompt(NOW)
    assert "2026-12-24 Thursday = yesterday (ഇന്നലെ)" in prompt
    assert "2026-12-26 Saturday = tomorrow (നാളെ)" in prompt
    assert "2027-01-01 Friday" in prompt
    assert "The time now is 6:05 PM." in prompt


def make_client(*replies: AIMessage | Exception) -> TestClient:
    graph, _ = make_graph(*replies)

    async def factory() -> Graph:
        return graph

    return TestClient(create_app(factory=factory))


def chat(client: TestClient, message: str = "ചോദ്യം") -> httpx2.Response:
    body = {"message": message, "conversation_id": CONVERSATION}
    response: httpx2.Response = client.post("/chat", json=body)
    return response


def test_chat_endpoint() -> None:
    client = make_client(call("web_search", query="q"), from_results("300 രൂപ.", "S1", "S2"))
    assert client.get("/health").json() == {"status": "ok"}
    response = chat(client)
    assert response.status_code == 200
    assert response.json() == {
        "reply": "300 രൂപ.",
        "sources": [
            {"name": "news.example", "url": "https://news.example/q", "date": "2026-12-23"},
            {"name": "blog.example", "url": "https://blog.example/q", "date": None},
        ],
    }
    assert Source.model_validate(response.json()["sources"][0]).date == date(2026, 12, 23)


def status_error(code: int, kind: type[openai.APIStatusError]) -> openai.APIStatusError:
    response = httpx2.Response(code, request=httpx2.Request("POST", "http://llm.test"))
    return kind("secret detail", response=response, body=None)


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (status_error(429, openai.RateLimitError), 429),
        (status_error(402, openai.APIStatusError), 503),
        (status_error(403, openai.PermissionDeniedError), 503),
        (status_error(500, openai.InternalServerError), 502),
    ],
)
def test_model_failures_are_translated(error: Exception, expected: int) -> None:
    response = chat(make_client(error))
    assert response.status_code == expected
    assert "secret" not in response.text


def test_endless_tool_calls_are_stopped() -> None:
    assert chat(make_client(*[call("get_chicken_price")] * 20)).status_code == 502


def test_recovers_after_tools_were_unavailable() -> None:
    graph, _ = make_graph(small_talk("ശരി"))
    attempts = 0

    async def factory() -> Graph:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise ConnectionError
        return graph

    client = TestClient(create_app(factory=factory))
    assert chat(client).status_code == 503
    assert chat(client).status_code == 200


@pytest.mark.parametrize(
    "body",
    [
        {"message": " ", "conversation_id": CONVERSATION},
        {"message": "ചോദ്യം", "conversation_id": "x"},
    ],
)
def test_rejects_bad_requests(body: dict[str, str]) -> None:
    assert make_client().post("/chat", json=body).status_code == 422


def test_a_chemical_strength_is_sent_back() -> None:
    given, model = ask(
        call("web_search", query="bud rot 1%"),
        from_results("1 ശതമാനം ബോർഡോ മിശ്രിതം തളിക്കുക.", "S1"),
        from_results("അളവ് കൃഷിഭവനിൽ ചോദിക്കുക.", "S1"),
    )
    assert given.reply == "അളവ് കൃഷിഭവനിൽ ചോദിക്കുക."
    assert "Krishi Bhavan" in model.seen[-1][-1].text
