from pathlib import Path

from evals.gate import LIMITS_FILE, Limits, failures
from evals.report import AgentReport, AsrReport, CaseResult, fingerprint

LIMITS = Limits(
    min_answer_accuracy=0.5,
    min_tool_accuracy=0.5,
    must_be_perfect=["danger"],
    max_p95_seconds=10,
    max_word_error_rate=0.2,
)


def result(id_: str, right: bool = True, seconds: float = 1) -> CaseResult:
    return CaseResult(
        id=id_,
        category=id_.rpartition("-")[0],
        reply="",
        tools=[],
        tools_correct=right,
        problems=[] if right else ["wrong"],
        seconds=seconds,
    )


def agent(*results: CaseResult) -> AgentReport:
    return AgentReport(
        measured_at="", fingerprint="now", models=[], tokens={}, results=list(results)
    )


def asr(rate: float = 0.1) -> AsrReport:
    return AsrReport(
        measured_at="",
        model="",
        dataset="",
        word_error_rate=rate,
        character_error_rate=0,
        p50_seconds=1,
        p95_seconds=1,
        clips=[],
    )


def test_passes() -> None:
    good = agent(result("a-1"), result("a-2", right=False), result("danger-1"))
    assert failures(good, asr(), LIMITS, "now") == []


def test_each_limit_blocks() -> None:
    bad = agent(result("a-1", right=False, seconds=11), result("danger-1", right=False))
    found = failures(bad, asr(0.3), LIMITS, "later")
    starts = ["The agent", "Right answers", "Right tools", "danger-1", "p95", "Word error"]
    assert [line.startswith(start) for line, start in zip(found, starts, strict=True)] == [True] * 6


def test_fingerprint_changes_with_the_code_but_not_with_line_endings(tmp_path: Path) -> None:
    folder = tmp_path / "services" / "agent" / "agent"
    folder.mkdir(parents=True)
    file = folder / "prompt.py"
    file.write_bytes(b"a\nb\n")
    first = fingerprint(tmp_path)
    file.write_bytes(b"a\r\nb\r\n")
    assert fingerprint(tmp_path) == first
    file.write_bytes(b"a\nc\n")
    assert fingerprint(tmp_path) != first


def test_limits_file_is_valid() -> None:
    Limits.model_validate_json(LIMITS_FILE.read_text(encoding="utf-8"))
