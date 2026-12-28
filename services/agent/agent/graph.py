"""LangGraph agent: look things up, then give a reply that the results support.

The model's first move for each question must be a tool call, so it cannot simply answer from
memory. The reply ends with the ids of the results it used, and its figures are checked against
those results before it is sent.
"""

import json
import re
from collections.abc import Callable, Sequence
from datetime import date, datetime, timedelta, timezone
from typing import Any

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import (
    AIMessage,
    AnyMessage,
    HumanMessage,
    RemoveMessage,
    SystemMessage,
    ToolMessage,
)
from langchain_core.tools import BaseTool
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, MessagesState, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.prebuilt import ToolNode
from pydantic import BaseModel, Field

from agent.calculator import calculate
from agent.doses import gives_dose
from agent.figures import unsupported_figures
from agent.prompt import build_system_prompt

IST = timezone(timedelta(hours=5, minutes=30))
HISTORY_MESSAGES = 16
# For one question. The last call may only reply.
MAX_MODEL_CALLS = 5
MAX_PARALLEL_LOOKUPS = 6
RECURSION_LIMIT = 2 * MAX_MODEL_CALLS + 2
MAX_SOURCES = 3
UNCONFIRMED = "ക്ഷമിക്കണം, ഇക്കാര്യം ഉറപ്പാക്കാൻ കഴിഞ്ഞില്ല."
UNCONFIRMED_PAGES = " കണ്ടെത്തിയ പേജുകൾ സ്ക്രീനിലുണ്ട്."
SOURCES_LINE = re.compile(r"\**SOURCES?\**:", re.IGNORECASE)
# Letters that are neither Malayalam nor English.
# "37.0" is read aloud as "thirty-seven point zero".
ZERO_DECIMALS = re.compile(r"(?<![\d.])(\d[\d,]*)\.0+(?![\d.]*\d)")
OTHER_SCRIPT = re.compile(r"[^\W\d_a-zA-Z\u0d00-\u0d7f]")
Day = date


class Source(BaseModel):
    """A page or service that a reply is based on."""

    name: str
    url: str
    # When it was published or measured, if known.
    date: Day | None = None


class Answer(BaseModel):
    reply: str
    # Empty for small talk, sums and questions back to the user.
    sources: list[Source]


class ReplyWithoutFacts(BaseModel):
    """Reply directly. Only for replies that state no fact about the world: a greeting or thanks,
    a question back to the user, today's date or the time, what you can do, repeating an earlier
    reply, a translation, a joke or story, or telling someone in danger to call 112. For anything
    else, look it up first."""

    reply: str = Field(description="The reply, in short spoken Malayalam")


class State(MessagesState):
    # These cover the current question only.
    sources: dict[str, Source]
    answer: Answer | None


Graph = CompiledStateGraph[State, None, State, State]


def now_in_india() -> datetime:
    return datetime.now(IST)


def recent_messages(messages: Sequence[AnyMessage]) -> list[AnyMessage]:
    """Keep the latest messages, starting at a user turn so tool calls stay paired."""
    recent = list(messages[-HISTORY_MESSAGES:])
    while recent and not isinstance(recent[0], HumanMessage):
        recent.pop(0)
    return recent


def current_turn(messages: Sequence[AnyMessage]) -> list[AnyMessage]:
    """Everything since the user's latest message."""
    last_user = max(i for i, item in enumerate(messages) if isinstance(item, HumanMessage))
    return list(messages[last_user + 1 :])


def parse_date(value: Any) -> date | None:
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError):
        return None


def number_sources(
    message: ToolMessage, sources: dict[str, Source], today: date
) -> dict[str, Source]:
    """Give each source in a tool result an id, and tell the model how old it is."""
    artifact = message.artifact if isinstance(message.artifact, dict) else {}
    content = artifact.get("structured_content")
    if not isinstance(content, dict) or not isinstance(content.get("sources"), list):
        return sources
    numbered, listed = dict(sources), []
    for item in content["sources"]:
        id_ = f"S{len(numbered) + 1}"
        published = parse_date(item.get("date"))
        numbered[id_] = Source(name=item["name"], url=item["url"], date=published)
        details = {key: value for key, value in item.items() if key not in ("id", "url", "date")}
        if published:
            details |= {"date": published.isoformat(), "days_old": (today - published).days}
        listed.append({"id": id_, **details})
    message.content = json.dumps({**content, "sources": listed}, ensure_ascii=False)
    return numbered


def cited_sources(ids: Sequence[str], sources: dict[str, Source]) -> list[Source]:
    """The first few sources with these ids, once per website."""
    chosen: dict[str, Source] = {}
    for id_ in ids:
        if id_ in sources:
            chosen.setdefault(sources[id_].name, sources[id_])
    return list(chosen.values())[:MAX_SOURCES]


def limit_lookups(message: AIMessage) -> AIMessage:
    """Drop repeated tool calls, and any beyond a sensible number."""
    unique = {json.dumps([call["name"], call["args"]]): call for call in message.tool_calls}
    return AIMessage(message.text, tool_calls=list(unique.values())[:MAX_PARALLEL_LOOKUPS])


def read_reply(message: AIMessage, sources: dict[str, Source]) -> Answer:
    """Separate the spoken reply from the line that names its sources."""
    if message.tool_calls:
        reply, cited = str(message.tool_calls[0]["args"].get("reply", "")), "none"
    else:
        reply, cited = (*SOURCES_LINE.split(message.text, maxsplit=1), "")[:2]
    # If the model forgot the line, show the best results rather than hide where it looked.
    ids = re.findall(r"S\d+", cited) if cited else list(sources)
    reply = ZERO_DECIMALS.sub(r"\1", " ".join(reply.split()))
    return Answer(reply=reply, sources=cited_sources(ids, sources))


def foreign_words(reply: str) -> list[str]:
    """Words that slipped in from another language. Names such as INCOIS are fine."""
    return [
        word
        for word in reply.split()
        if OTHER_SCRIPT.search(word) or re.fullmatch(r"[a-z]{4,}", word.strip(".,?!()"))
    ]


def build_graph(
    model: BaseChatModel,
    tools: Sequence[BaseTool],
    now: Callable[[], datetime] = now_in_india,
) -> Graph:
    lookups = [*tools, calculate]
    lookup_names = {tool.name for tool in lookups}
    lookup_node = ToolNode(lookups, handle_tool_errors=True)
    first_call = model.bind_tools([*lookups, ReplyWithoutFacts], tool_choice="required")
    later_call = model.bind_tools(lookups, tool_choice="auto")
    last_call = model.bind_tools(lookups, tool_choice="none")

    def find_problem(answer: Answer, evidence: str) -> str | None:
        if not answer.reply:
            return "Your reply was empty. Reply again."
        if gives_dose(answer.reply):
            return (
                "Your reply was not sent, because it gives a medicine dose or the strength of a "
                "farm chemical. Say it again without the amount, and send the user to a doctor or "
                "Krishi Bhavan for it. Do not mention this message."
            )
        if figures := unsupported_figures(answer.reply, evidence):
            return (
                f"Your reply was not sent. These figures are not in any result: "
                f"{', '.join(figures)}. Look them up, leave them out, or say that you could not "
                "confirm them. Do not mention this message."
            )
        return None

    async def respond(state: State) -> dict[str, Any]:
        """Ask the model for a lookup or a reply, and give it one chance to correct a reply."""
        turn = current_turn(state["messages"])
        prompt = build_system_prompt(now())
        messages = [SystemMessage(prompt), *recent_messages(state["messages"])]
        evidence = "\n".join([prompt, *(message.text for message in state["messages"])])
        calls = sum(isinstance(message, AIMessage) for message in turn)
        if calls == 0:
            chosen = first_call
        else:
            chosen = later_call if calls < MAX_MODEL_CALLS - 1 else last_call
        accepted: Answer | None = None
        for _ in range(2):
            message = await chosen.ainvoke(messages)
            if any(call["name"] in lookup_names for call in message.tool_calls):
                return {"messages": [limit_lookups(message)]}
            result = read_reply(message, state["sources"])
            problem = find_problem(result, evidence)
            if problem is None:
                accepted = result
                # Replies without facts may be translations, so they may use any language.
                words = [] if message.tool_calls else foreign_words(result.reply)
                if not words:
                    break
                problem = f"Say that again fully in Malayalam, without: {', '.join(words)}"
            messages = [*messages, AIMessage(result.reply or "-"), HumanMessage(problem)]
            chosen = later_call
        if accepted is None:
            pages = cited_sources(list(state["sources"]), state["sources"])
            text = UNCONFIRMED + (UNCONFIRMED_PAGES if pages else "")
            accepted = Answer(reply=text, sources=pages)
        # Keep only the question and the reply, so that later questions are looked up afresh.
        used = [RemoveMessage(id=message.id) for message in turn if message.id]
        return {"messages": [*used, AIMessage(accepted.reply)], "answer": accepted}

    async def look_up(state: State) -> dict[str, Any]:
        found: list[ToolMessage] = (await lookup_node.ainvoke(state))["messages"]
        sources = state["sources"]
        for message in found:
            sources = number_sources(message, sources, now().date())
        return {"messages": found, "sources": sources}

    def next_step(state: State) -> str:
        return END if state["answer"] else "look_up"

    graph = StateGraph(State)
    graph.add_node("respond", respond)
    graph.add_node("look_up", look_up)
    graph.add_edge(START, "respond")
    graph.add_conditional_edges("respond", next_step, ["look_up", END])
    graph.add_edge("look_up", "respond")
    return graph.compile(checkpointer=InMemorySaver())


async def answer(graph: Graph, message: str, conversation_id: str) -> Answer:
    question = State(messages=[HumanMessage(message)], sources={}, answer=None)
    result = await graph.ainvoke(
        question,
        {"configurable": {"thread_id": conversation_id}, "recursion_limit": RECURSION_LIMIT},
    )
    return Answer.model_validate(result["answer"])
