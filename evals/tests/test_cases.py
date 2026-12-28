"""The questions must fit the frozen world: right tool names, and figures that the tools return."""

import json
import re
from datetime import timedelta

import pytest
from agent.figures import read_figures, supports

from evals.cases import load_cases
from evals.world import SEARCH_FILE, frozen_world, tool_calls

CASES = load_cases()
GOODS = (
    "tomato;small onion;big onion;potato;green chilli;milk;sugar;egg;black pepper;rubber;cardamom;"
    "coconut;coconut oil;copra;arecanut;tapioca;carrot;lady's finger;brinjal;garlic;matta rice;"
    "green gram;dry chilli;pineapple;coffee;cabbage"
).split(";")
PLACES = [
    *((name, "Kerala") for name in ("Palakkad", "Thrissur", "Alappuzha", "Kozhikode")),
    ("Ooty", "Tamil Nadu"),
]


def test_there_are_over_100_questions_with_unique_ids() -> None:
    assert len(CASES) > 100
    assert len({case.id for case in CASES}) == len(CASES)


def test_every_question_checks_something() -> None:
    small_talk = {"chat-02", "chat-07"}
    for case in CASES:
        checked = case.numbers or case.says or case.never or case.rain is not None
        assert checked or case.id in small_talk, case.id
        for pattern in [*case.says, *case.never]:
            re.compile(pattern)


async def test_expected_figures_and_tools_are_in_the_frozen_world() -> None:
    async with frozen_world() as (tools, now, network):
        tool_calls.set([])
        by_name = {tool.name: tool for tool in tools}
        known = {name for case in CASES for name in [*case.tools, *case.optional]}
        assert known == set(by_name)

        async def call(name: str, **arguments: str) -> str:
            return str(await by_name[name].ainvoke(arguments))

        texts = [
            await call("get_chicken_price"),
            await call("get_gold_price"),
            await call("get_sea_warnings", day=now.date().isoformat()),
            SEARCH_FILE.read_text(encoding="utf-8"),
            *[await call("get_commodity_price", item=item) for item in GOODS],
        ]
        for place, state in PLACES:
            for offset in range(3):
                day = (now.date() + timedelta(days=offset)).isoformat()
                texts.append(await call("get_forecast", place=place, day=day, state=state))
        assert network.missing == []
        evidence = read_figures("\n".join(texts))
        for case in CASES:
            # Dates, the time and the emergency number come from the prompt.
            if case.computed or case.category in ("chat", "danger"):
                continue
            for value in (value for group in case.numbers for value in group):
                claim = read_figures(f"{value:.10g}")[0]
                assert any(supports(figure, claim) for figure in evidence), (case.id, value)


async def test_the_world_is_offline_and_logs_calls() -> None:
    async with frozen_world() as (tools, _, network):
        called: list[str] = []
        tool_calls.set(called)
        by_name = {tool.name: tool for tool in tools}
        place = {"place": "Delhi", "state": "Delhi", "day": "2026-12-29"}
        reply = str(await by_name["get_forecast"].ainvoke(place))
        assert "not available" in reply
        assert network.missing
        assert called == ["get_forecast"]
        found = str(await by_name["web_search"].ainvoke({"query": "Sardine price Kerala"}))
        assert "217" in found
        assert "found nothing" in str(await by_name["web_search"].ainvoke({"query": "xyz"}))


@pytest.mark.parametrize("topic", json.loads(SEARCH_FILE.read_text(encoding="utf-8")))
def test_test_pages_use_reserved_addresses(topic: dict[str, list[dict[str, str]]]) -> None:
    assert all(re.match(r"https://[\w.-]+\.example/", page["url"]) for page in topic["pages"])
