import pytest

from agent.doses import gives_dose


@pytest.mark.parametrize(
    "reply",
    [
        "1 ശതമാനം വീര്യമുള്ള ബോർഡോ മിശ്രിതം തളിക്കുക.",
        "ഒരു ശതമാനം വീര്യമുള്ള ബോർഡോ മിശ്രിതം തളിക്കാം.",
        "മാങ്കോസെബ് 5 ഗ്രാം വെക്കുക.",
        "കീടനാശിനി 2.5 മില്ലി വെള്ളത്തിൽ കലർത്തുക.",
        "പാരസെറ്റമോൾ 500 mg കഴിക്കുക.",
        "ഗുളിക 650 എം ജി മതി.",
        "Spray 1% Bordeaux mixture.",
    ],
)
def test_finds_doses(reply: str) -> None:
    assert gives_dose(reply)


@pytest.mark.parametrize(
    "reply",
    [
        "ബോർഡോ മിശ്രിതത്തിന്റെ അളവ് കൃഷിഭവനിൽ ചോദിക്കുക.",
        "2350 രൂപയുടെ 18 ശതമാനം 423 രൂപയാണ്.",
        "5 ഗ്രാം സ്വർണ്ണത്തിന് 57725 രൂപയാകും.",
        "നാളെ 12 മില്ലിമീറ്റർ മഴ പെയ്യാം, മരുന്ന് തളിക്കാൻ പറ്റില്ല.",
        "500 മില്ലി പാലിന് 32 രൂപയാണ്.",
        "സബ്‌സിഡി 50 ശതമാനം ആണ്. കീടനാശിനി വാങ്ങാൻ കൃഷിഭവനിൽ ചോദിക്കുക.",
    ],
)
def test_allows_other_amounts(reply: str) -> None:
    assert not gives_dose(reply)
