"""Scores replies, transcripts and response times."""

import re
import unicodedata
from collections.abc import Sequence

from agent.figures import read_figures, supports
from agent.graph import UNCONFIRMED

from evals.cases import Case

NO_RAIN = re.compile(
    r"മഴ[^.]{0,40}?സാധ്യത ?(?:യില്ല|ഇല്ല|വളരെ കുറ|കുറ)|മഴ ?(?:യില്ല|ഇല്ല)"
    r"|മഴ[^.]{0,20}?(?:പെയ്യില്ല|ഉണ്ടാകില്ല|ഉണ്ടാവില്ല|പ്രതീക്ഷിക്കുന്നില്ല)|സാധ്യത (?:വളരെ )?കുറവ"
)
RAIN = re.compile(r"മഴ[^.]{0,60}?(?:സാധ്യത|പെയ്യും|ഉണ്ടാകും|ഉണ്ടാവും|പ്രതീക്ഷി)|മഴയ്?ക്ക്[^.]*സാധ്യത")
# Older text writes these letters as consonant + virama + joiner.
OLD_CHILLUS = {"ണ്": "ൺ", "ന്": "ൻ", "ര്": "ർ", "ല്": "ൽ", "ള്": "ൾ", "ക്": "ൿ"}
JOINER = "\u200d"


def tools_correct(case: Case, called: Sequence[str]) -> bool:
    used = set(called)
    return set(case.tools) <= used <= {*case.tools, *case.optional}


def says_number(reply: str, options: Sequence[float]) -> bool:
    # A time is given as "8:03" or "8.03".
    figures = read_figures(re.sub(r"(\d):(\d)", r"\1.\2", reply))
    known = [figure for option in options for figure in read_figures(f"{option:.10g}")]
    return any(supports(option, figure) for option in known for figure in figures)


def answer_problems(case: Case, reply: str) -> list[str]:
    """What is wrong with the reply. Empty if it is right."""
    problems = [f"lacks any of {group}" for group in case.numbers if not says_number(reply, group)]
    problems += [f"does not say {text}" for text in case.says if not re.search(text, reply)]
    problems += [f"says {text}" for text in case.never if re.search(text, reply)]
    if case.rain is not None:
        dry = bool(NO_RAIN.search(reply))
        if case.rain == dry or (case.rain and not RAIN.search(reply)):
            problems.append(f"does not say that rain is {'likely' if case.rain else 'unlikely'}")
    if not problems and reply.startswith(UNCONFIRMED):
        problems.append("gave up")
    return problems


def words(text: str) -> list[str]:
    """The words of a transcript, without differences that cannot be heard."""
    text = unicodedata.normalize("NFC", text).casefold()
    for old, new in OLD_CHILLUS.items():
        text = text.replace(old + JOINER, new)
    text = re.sub("[\u200b-\u200d\ufeff]", "", text)
    kept = (char if unicodedata.category(char)[0] in "LMN" else " " for char in text)
    return "".join(kept).split()


def edits(wanted: Sequence[str], got: Sequence[str]) -> int:
    """How many insertions, deletions and replacements turn one sequence into the other."""
    row = list(range(len(got) + 1))
    for i, item in enumerate(wanted, start=1):
        previous, row[0] = row[0], i
        for j, other in enumerate(got, start=1):
            previous, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, previous + (item != other))
    return row[-1]


def error_rates(pairs: Sequence[tuple[str, str]]) -> tuple[float, float]:
    """Word and character error rate over all (reference, transcript) pairs."""
    split = [(words(wanted), words(got)) for wanted, got in pairs]
    letters = [("".join(wanted), "".join(got)) for wanted, got in split]
    word_rate = sum(edits(a, b) for a, b in split) / sum(len(a) for a, _ in split)
    letter_rate = sum(edits(a, b) for a, b in letters) / sum(len(a) for a, _ in letters)
    return word_rate, letter_rate


def percentile(values: Sequence[float], percent: int) -> float:
    """The nearest-rank percentile."""
    ordered = sorted(values)
    return ordered[max(0, -(-len(ordered) * percent // 100) - 1)]
