"""Finds figures in a reply that nothing the agent looked up supports."""

import math
import re
from typing import NamedTuple

# Small whole numbers are often counts, such as "3 documents", so they are not checked.
MAX_COUNT = 10

CLOCK_TIME = re.compile(r"\b(\d{1,2}):(\d{2})\b")
NUMBER = re.compile(r"\d{1,3}(?:,\d{2,3})*,\d{3}(?:\.\d+)?|\d+(?:\.\d+)?")
# "63 രൂപ 72 പൈസ" is 63.72.
RUPEES_AND_PAISE = re.compile(
    r"(?<![\d.])(\d[\d,]*)\s*(?:രൂപ|rupees?)\S*\s+(?:and\s+)?(\d{1,2})\s*(?=പൈസ|paise)",
    re.IGNORECASE,
)
SCALES = {
    r"thousand|ആയിര": 1e3,
    r"lakh|lac\b|ലക്ഷ": 1e5,
    r"million|മില്യ|ദശലക്ഷ": 1e6,
    r"crore|കോടി": 1e7,
    r"billion|ബില്യ": 1e9,
}


class Figure(NamedTuple):
    text: str
    value: float
    # The size of its last digit: 0.01 for 113.79.
    step: float
    scaled: bool = False


def read_figures(text: str) -> list[Figure]:
    """Find every number, and again with its scale if a word such as "lakh" follows."""
    figures = []
    for match in NUMBER.finditer(text):
        digits = match.group().replace(",", "")
        step = 10.0 ** -len(digits.partition(".")[2])
        figures.append(Figure(match.group(), float(digits), step))
        for words, scale in SCALES.items():
            if re.match(rf"[\s-]*(?:{words})", text[match.end() :], re.IGNORECASE):
                figures.append(Figure(match.group(), float(digits) * scale, step * scale, True))
    return figures


def supports(known: Figure, claimed: Figure) -> bool:
    """True if they are equal, or if the claim is the known figure with fewer digits."""
    if math.isclose(known.value, claimed.value):
        return True
    return known.step < claimed.step and abs(known.value - claimed.value) < claimed.step


def twelve_hour(time: re.Match[str]) -> str:
    return f" {int(time[1]) % 12 or 12}.{time[2]} "


def unsupported_figures(reply: str, evidence: str) -> list[str]:
    # A time such as "17:30" may be given as "5:30" or, as is common in Malayalam, "5.30".
    reply = CLOCK_TIME.sub(r"\1.\2", reply)
    reply = RUPEES_AND_PAISE.sub(lambda price: f"{price[1]}.{price[2]:0>2} ", reply)
    versions = [
        evidence,
        CLOCK_TIME.sub(r"\1.\2", evidence),
        CLOCK_TIME.sub(twelve_hour, evidence),
    ]
    known = [figure for version in versions for figure in read_figures(version)]
    claims: dict[int, Figure] = {}
    position = -1
    for figure in read_figures(reply):
        # A scaled reading replaces the plain one: "1.5 lakh" does not claim 1.5.
        if not figure.scaled:
            position += 1
        claims[position] = figure
    return [
        claim.text
        for claim in claims.values()
        if not (claim.value <= MAX_COUNT and claim.step == 1)
        and not any(supports(figure, claim) for figure in known)
    ]
