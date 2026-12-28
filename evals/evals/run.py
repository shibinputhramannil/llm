"""Ask the agent every question: python -m evals.run

Uses the same models and settings as the running app. Questions start a few seconds apart, to
stay under the free limit on requests per minute.
"""

import argparse
import asyncio
import logging
import time
from datetime import UTC, datetime
from uuid import uuid4

import openai
from agent.config import Settings
from agent.graph import Graph, answer, build_graph
from agent.model import build_model
from langchain_core.callbacks import get_usage_metadata_callback
from langgraph.errors import GraphRecursionError

from evals.cases import Case, load_cases
from evals.report import AGENT_REPORT, AgentReport, CaseResult, fingerprint
from evals.scoring import answer_problems, tools_correct
from evals.world import frozen_world, tool_calls

ATTEMPTS = 3
RETRY_SECONDS = 20


async def ask(graph: Graph, case: Case, retry_seconds: float = RETRY_SECONDS) -> CaseResult:
    """Ask one question, and again if the model was unavailable."""
    called: list[str] = []
    tool_calls.set(called)
    error, reply, seconds, attempt = None, "", 0.0, 0
    for attempt in range(ATTEMPTS):
        conversation = str(uuid4())
        try:
            for turn in case.turns:
                called.clear()
                started = time.perf_counter()
                reply = (await answer(graph, turn, conversation)).reply
                seconds = time.perf_counter() - started
            error = None
            break
        except (openai.APIError, GraphRecursionError) as failure:
            error, reply = type(failure).__name__, ""
            called.clear()
            if attempt < ATTEMPTS - 1:
                await asyncio.sleep(retry_seconds)
    return CaseResult(
        id=case.id,
        category=case.category,
        reply=reply,
        tools=sorted(called),
        tools_correct=error is None and tools_correct(case, called),
        problems=[] if error else answer_problems(case, reply),
        seconds=round(seconds, 2),
        error=error,
        retries=attempt,
    )


async def run(cases: list[Case], settings: Settings, interval: float) -> AgentReport:
    async with frozen_world() as (tools, moment, _):
        graph = build_graph(build_model(settings), tools, now=lambda: moment)

        async def later(position: int, case: Case) -> CaseResult:
            await asyncio.sleep(position * interval)
            result = await ask(graph, case)
            print(result.id, "ok" if result.correct else "WRONG", f"{result.seconds:.1f}s")
            return result

        with get_usage_metadata_callback() as usage:
            results = await asyncio.gather(*(later(i, case) for i, case in enumerate(cases)))
    tokens = {
        model: {"input": used["input_tokens"], "output": used["output_tokens"]}
        for model, used in usage.usage_metadata.items()
    }
    return AgentReport(
        measured_at=datetime.now(UTC).isoformat(timespec="seconds"),
        fingerprint=fingerprint(),
        models=settings.llm_model_list,
        tokens=tokens,
        results=results,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--only", help="ids that start with this; the results are not saved")
    parser.add_argument("--interval", type=float, default=8, help="seconds between questions")
    options = parser.parse_args()
    logging.disable(logging.WARNING)
    cases = [case for case in load_cases() if case.id.startswith(options.only or "")]
    report = asyncio.run(run(cases, Settings(), options.interval))
    print(report.summary())
    if not options.only:
        AGENT_REPORT.write_text(report.model_dump_json(indent=1) + "\n", "utf-8", newline="\n")


if __name__ == "__main__":
    main()
