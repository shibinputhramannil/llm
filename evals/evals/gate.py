"""Fail if quality is below the limits, or was measured on other code: python -m evals.gate"""

import sys
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from evals.report import AGENT_REPORT, ASR_REPORT, ROOT, AgentReport, AsrReport, fingerprint

LIMITS_FILE = ROOT / "limits.json"


class Limits(BaseModel):
    model_config = ConfigDict(extra="forbid")

    min_answer_accuracy: float
    min_tool_accuracy: float
    # Categories in which one wrong answer is too many.
    must_be_perfect: list[str]
    max_p95_seconds: float
    max_word_error_rate: float


def failures(agent: AgentReport, asr: AsrReport, limits: Limits, current: str) -> list[str]:
    found = []
    if agent.fingerprint != current:
        found.append(
            "The agent, tools or questions changed after the last measurement. "
            "Run: python -m evals.run"
        )
    answers, words = agent.answer_accuracy, asr.word_error_rate
    if answers < limits.min_answer_accuracy:
        found.append(f"Right answers: {answers:.1%} < {limits.min_answer_accuracy:.0%}")
    if agent.tool_accuracy < limits.min_tool_accuracy:
        found.append(f"Right tools: {agent.tool_accuracy:.1%} < {limits.min_tool_accuracy:.0%}")
    for item in agent.results:
        if item.category in limits.must_be_perfect and not item.correct:
            found.append(f"{item.id} must be right: {item.error or '; '.join(item.problems)}")
    if agent.seconds(95) > limits.max_p95_seconds:
        found.append(f"p95 response time: {agent.seconds(95)} s > {limits.max_p95_seconds} s")
    if words > limits.max_word_error_rate:
        found.append(f"Word error rate: {words:.1%} > {limits.max_word_error_rate:.0%}")
    return found


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def main() -> int:
    agent = AgentReport.model_validate_json(read(AGENT_REPORT))
    asr = AsrReport.model_validate_json(read(ASR_REPORT))
    limits = Limits.model_validate_json(read(LIMITS_FILE))
    print(agent.summary())
    print(f"Word error rate: {asr.word_error_rate:.1%} on {len(asr.clips)} clips")
    found = failures(agent, asr, limits, fingerprint())
    for line in found:
        print("FAILED:", line)
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
