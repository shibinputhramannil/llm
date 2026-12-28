from typing import Any

import httpx2
import openai
import pytest
from agent.graph import Answer

from evals import run
from evals.cases import Case
from evals.world import tool_calls

CASE = Case(id="gold-1", turns=["ഒന്ന്", "രണ്ട്"], tools=["get_gold_price"], numbers=[[160]])


async def test_only_the_last_turn_is_scored(monkeypatch: pytest.MonkeyPatch) -> None:
    conversations = set()

    async def reply(_: Any, message: str, conversation: str) -> Answer:
        conversations.add(conversation)
        tool_calls.get().append("get_gold_price" if message == "രണ്ട്" else "web_search")
        return Answer(reply=f"{message} 160 രൂപ", sources=[])

    monkeypatch.setattr(run, "answer", reply)
    result = await run.ask(None, CASE)
    assert result.correct and result.tools_correct
    assert result.tools == ["get_gold_price"]
    assert len(conversations) == 1


async def test_retries_and_then_reports_an_error(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = 0

    async def fail(*_: Any) -> Answer:
        nonlocal calls
        calls += 1
        raise openai.APITimeoutError(httpx2.Request("POST", "https://llm.example"))

    monkeypatch.setattr(run, "answer", fail)
    result = await run.ask(None, CASE, retry_seconds=0)
    assert calls == run.ATTEMPTS
    assert result.error == "APITimeoutError"
    assert not result.correct and not result.tools_correct
