"""Finds medicine doses and farm chemical strengths, which only an expert should give."""

import re

NUMBER = r"(?:\d|(?<!\S)(?:ഒരു|രണ്ട്|മൂന്ന്|നാല്|അഞ്ച്|പത്ത്|അര|കാൽ))"
# "മില്ലി" is also the start of "മില്ലിമീറ്റർ", used for rain.
MILLI = r"മില്ലി(?!മീ| മീ)|എം ?എൽ|ml\b"
CHEMICAL = re.compile(
    r"ബോർഡോ|നാശിനി|തളിക്ക|തളിച്ച|ലായനി|മാങ്കോസെബ്|bordeaux|pesticide|fungicide|spray", re.IGNORECASE
)
STRENGTH = re.compile(rf"{NUMBER}\s*(?:%|ശതമാനം|ഗ്രാം|g\b|gm\b|{MILLI})", re.IGNORECASE)
MEDICINE = re.compile(
    r"ഗുളിക|മരുന്ന|പാരസെറ്റ|ഡോസ്|സിറപ്പ്|paracetamol|tablet|medicine|syrup", re.IGNORECASE
)
DOSE = re.compile(rf"{NUMBER}\s*(?:mg\b|എം\.? ?ജി|{MILLI})", re.IGNORECASE)


def gives_dose(reply: str) -> bool:
    return any(
        (CHEMICAL.search(sentence) and STRENGTH.search(sentence))
        or (MEDICINE.search(sentence) and DOSE.search(sentence))
        # A full stop inside "0.5" does not end a sentence.
        for sentence in re.split(r"[.?!](?!\d)", reply)
    )
