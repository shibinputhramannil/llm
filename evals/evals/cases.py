"""The questions, and what a right answer to each must contain."""

from pathlib import Path

from pydantic import BaseModel, ConfigDict

CASES_FILE = Path(__file__).resolve().parent.parent / "cases" / "agent.jsonl"


class Case(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    # What the user says, in order. Only the last reply is scored.
    turns: list[str]
    # Every one of these must be called for the last turn, and nothing else but the optional ones.
    tools: list[str]
    optional: list[str] = []
    # One figure of each group must be in the reply.
    numbers: list[list[float]] = []
    # The figures are sums, so they are not in any tool result.
    computed: bool = False
    # Whether the reply must say that rain is likely, or that it is not.
    rain: bool | None = None
    # Patterns that must all be found in the reply, and patterns that must not.
    says: list[str] = []
    never: list[str] = []

    @property
    def category(self) -> str:
        return self.id.rpartition("-")[0]


def load_cases(path: Path = CASES_FILE) -> list[Case]:
    lines = path.read_text(encoding="utf-8").splitlines()
    return [Case.model_validate_json(line) for line in lines if line.strip()]
