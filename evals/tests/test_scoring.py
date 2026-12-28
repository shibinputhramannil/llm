import pytest

from evals.cases import Case
from evals.scoring import answer_problems, edits, error_rates, percentile, tools_correct, words


def case(**fields: object) -> Case:
    return Case.model_validate({"id": "x-1", "turns": ["?"], "tools": []} | fields)


@pytest.mark.parametrize(
    ("called", "right"),
    [(["a"], True), (["a", "a", "b"], True), ([], False), (["a", "c"], False), (["b"], False)],
)
def test_tools(called: list[str], right: bool) -> None:
    assert tools_correct(case(tools=["a"], optional=["b"]), called) is right


@pytest.mark.parametrize(
    ("group", "reply", "right"),
    [
        ([34.71], "തക്കാളിക്ക് 34.71 രൂപ", True),
        ([34.71], "ഏകദേശം 35 രൂപ", True),
        ([34.71], "36 രൂപ", False),
        ([92360], "92,360 രൂപ", True),
        ([1000000], "10 ലക്ഷം രൂപ", True),
        ([8.03], "സമയം 8:03", True),
        ([132, 138], "138 രൂപ", True),
    ],
)
def test_numbers(group: list[float], reply: str, right: bool) -> None:
    assert (answer_problems(case(numbers=[group]), reply) == []) is right


@pytest.mark.parametrize(
    ("reply", "rain"),
    [
        ("നാളെ കോഴിക്കോട് മഴയ്ക്ക് സാധ്യതയില്ല.", False),
        ("നാളെ മഴ പെയ്യാൻ സാധ്യത കുറവാണ്.", False),
        ("നാളെ മഴ പെയ്യാൻ വളരെ സാധ്യതയുണ്ട്.", True),
        ("ഉച്ചയ്ക്ക് ശേഷം നേരിയ മഴ പെയ്യാൻ സാധ്യത കൂടുതലാണ്.", True),
    ],
)
def test_rain(reply: str, rain: bool) -> None:
    assert answer_problems(case(rain=rain), reply) == []
    assert answer_problems(case(rain=not rain), reply) != []


def test_patterns_and_giving_up() -> None:
    checked = case(says=["പെരിയാ"], never=["99999"])
    assert answer_problems(checked, "പെരിയാർ ആണ്") == []
    assert len(answer_problems(checked, "99999")) == 2
    assert answer_problems(case(), "ക്ഷമിക്കണം, ഇക്കാര്യം ഉറപ്പാക്കാൻ കഴിഞ്ഞില്ല.") == ["gave up"]


def test_words_ignore_punctuation_and_old_spelling() -> None:
    assert words("അവന്\u200d, വന്നു.") == ["അവൻ", "വന്നു"]


def test_error_rates() -> None:
    assert edits("kitten", "sitting") == 3
    assert edits([], ["a"]) == 1
    word_rate, letter_rate = error_rates([("ഒന്ന് രണ്ട്", "ഒന്ന് രണ്ട്"), ("a b", "a c")])
    assert word_rate == 1 / 4
    assert 0 < letter_rate < word_rate


def test_percentile() -> None:
    assert percentile([3, 1, 2, 4], 50) == 2
    assert percentile([3, 1, 2, 4], 95) == 4
    assert percentile([5], 50) == 5
