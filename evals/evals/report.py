"""The measured results: what is stored, what is summarised, and which code they belong to."""

import hashlib
from collections import defaultdict
from pathlib import Path

from pydantic import BaseModel

from evals.scoring import percentile

ROOT = Path(__file__).resolve().parent.parent
REPO = ROOT.parent
AGENT_REPORT = ROOT / "results" / "agent.json"
ASR_REPORT = ROOT / "results" / "asr.json"
# A change to any of these can change the answers.
MEASURED = [
    "services/agent/agent/*.py",
    "mcp_servers/*/*_mcp/*.py",
    "evals/cases/*.jsonl",
    "evals/recordings/*.json",
]


def fingerprint(root: Path = REPO) -> str:
    digest = hashlib.sha256()
    for path in sorted(file for pattern in MEASURED for file in root.glob(pattern)):
        digest.update(path.relative_to(root).as_posix().encode())
        # Git may change line endings on Windows.
        digest.update(path.read_bytes().replace(b"\r\n", b"\n"))
    return digest.hexdigest()[:16]


class CaseResult(BaseModel):
    id: str
    category: str
    reply: str
    tools: list[str]
    tools_correct: bool
    problems: list[str]
    seconds: float
    # Set if no reply came, even after retries.
    error: str | None = None
    retries: int = 0

    @property
    def correct(self) -> bool:
        return self.error is None and not self.problems


class AgentReport(BaseModel):
    measured_at: str
    fingerprint: str
    models: list[str]
    # Tokens by model that answered.
    tokens: dict[str, dict[str, int]]
    results: list[CaseResult]

    @property
    def answer_accuracy(self) -> float:
        return sum(result.correct for result in self.results) / len(self.results)

    @property
    def tool_accuracy(self) -> float:
        good = sum(result.error is None and result.tools_correct for result in self.results)
        return good / len(self.results)

    def seconds(self, percent: int) -> float:
        return percentile([item.seconds for item in self.results if not item.error], percent)

    def summary(self) -> str:
        lines = [
            f"Questions: {len(self.results)}, "
            f"without a reply: {sum(item.error is not None for item in self.results)}",
            f"Right answers: {self.answer_accuracy:.1%}",
            f"Right tools: {self.tool_accuracy:.1%}",
            f"Response time: p50 {self.seconds(50):.1f} s, p95 {self.seconds(95):.1f} s",
        ]
        groups: dict[str, list[bool]] = defaultdict(list)
        for item in self.results:
            groups[item.category].append(item.correct)
        lines += [f"  {name}: {sum(good)}/{len(good)}" for name, good in groups.items()]
        for item in self.results:
            if not item.correct or not item.tools_correct:
                reason = item.error or "; ".join(item.problems) or "wrong tools"
                lines.append(f"- {item.id} {item.tools} {reason}\n    {item.reply}")
        return "\n".join(lines)


class Clip(BaseModel):
    id: str
    reference: str
    transcript: str
    seconds: float


class AsrReport(BaseModel):
    measured_at: str
    model: str
    dataset: str
    word_error_rate: float
    character_error_rate: float
    p50_seconds: float
    p95_seconds: float
    clips: list[Clip]
