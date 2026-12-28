import pytest

from agent.figures import unsupported_figures


@pytest.mark.parametrize(
    ("reply", "evidence"),
    [
        ("കിലോയ്ക്ക് 131 രൂപ", '{"Kozhikode": 131.0}'),
        ("93,320 രൂപ", "gold_22k_per_pavan: 93320.0"),
        ("1,50,000 രൂപ", "Rs.150,000"),
        ("ഏകദേശം 114 രൂപ", "₹113.79"),
        ("ഏകദേശം 113.8 രൂപ", "₹113.79"),
        ("ഡിസംബർ 24", "2026-12-24"),
        ("22 കാരറ്റ്", "22K916"),
        ("രാവിലെ 10.30", "10:30 AM"),
        ("വൈകിട്ട് 5:45", "last bus 17:45"),
        ("രാത്രി 12.10", "first bus 00:10"),
        ("1.5 ലക്ഷം രൂപ", "₹1,50,000"),
        ("1,50,000 രൂപ", "Rs 1.5 lakh"),
        ("3.5 കോടി ആളുകൾ", "35.3 million people"),
        ("RA 890156", "First prize: RA 890156"),
        ("3 രേഖകൾ വേണം", "Aadhaar, ration card, bank book"),
        ("സംഖ്യയില്ല", ""),
    ],
)
def test_accepts_figures_from_the_evidence(reply: str, evidence: str) -> None:
    assert unsupported_figures(reply, evidence) == []


@pytest.mark.parametrize(
    ("reply", "evidence", "wrong"),
    [
        ("145 രൂപ", "131", ["145"]),
        ("72 രൂപ", "63.72", ["72"]),
        ("113.79 രൂപ", "about 114", ["113.79"]),
        ("1.5 കോടി", "1.5 lakh", ["1.5"]),
        ("7.5 രൂപ", "8", ["7.5"]),
        ("131 രൂപ, 250 രൂപ, 99 രൂപ", "131", ["250", "99"]),
        ("13,100 രൂപ", "131", ["13,100"]),
        ("വൈകിട്ട് 5:45", "last bus 17:15", ["5.45"]),
    ],
)
def test_reports_figures_that_are_not_in_it(reply: str, evidence: str, wrong: list[str]) -> None:
    assert unsupported_figures(reply, evidence) == wrong


@pytest.mark.parametrize(
    ("reply", "wrong"),
    [
        ("ലിറ്ററിന് 63 രൂപ 72 പൈസയാണ്", []),
        ("1,144 രൂപയും 5 പൈസയും", []),
        ("63 rupees and 72 paise", []),
        ("ലിറ്ററിന് 63 രൂപ 27 പൈസയാണ്", ["63.27"]),
        ("63 രൂപയ്ക്ക് 72 കിലോ", ["72"]),
    ],
)
def test_rupees_and_paise(reply: str, wrong: list[str]) -> None:
    assert unsupported_figures(reply, "63.72 and 1144.05") == wrong
