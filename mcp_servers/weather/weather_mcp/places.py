"""Kerala districts and their older English names.

The geocoder cannot be trusted with these: it places "Calicut" in the Andaman Islands, returns
airports for "Cochin" and "Trivandrum", and does not know "Wayanad".
"""

from typing import NamedTuple


class Place(NamedTuple):
    name: str
    state: str
    latitude: float
    longitude: float


def _kerala(name: str, latitude: float, longitude: float) -> Place:
    return Place(name, "Kerala", latitude, longitude)


THIRUVANANTHAPURAM = _kerala("Thiruvananthapuram", 8.49, 76.95)
KOLLAM = _kerala("Kollam", 8.88, 76.58)
ALAPPUZHA = _kerala("Alappuzha", 9.49, 76.33)
KOCHI = _kerala("Kochi", 9.94, 76.26)
THRISSUR = _kerala("Thrissur", 10.52, 76.22)
PALAKKAD = _kerala("Palakkad", 10.77, 76.65)
KOZHIKODE = _kerala("Kozhikode", 11.25, 75.78)
WAYANAD = _kerala("Wayanad (Kalpetta)", 11.61, 76.08)
KANNUR = _kerala("Kannur", 11.87, 75.36)
KASARAGOD = _kerala("Kasaragod", 12.50, 74.99)

KNOWN_PLACES: dict[str, Place] = {
    "thiruvananthapuram": THIRUVANANTHAPURAM,
    "trivandrum": THIRUVANANTHAPURAM,
    "kollam": KOLLAM,
    "quilon": KOLLAM,
    "pathanamthitta": _kerala("Pathanamthitta", 9.27, 76.78),
    "alappuzha": ALAPPUZHA,
    "alleppey": ALAPPUZHA,
    "kottayam": _kerala("Kottayam", 9.59, 76.52),
    "idukki": _kerala("Idukki", 9.85, 76.97),
    "ernakulam": _kerala("Ernakulam", 9.97, 76.29),
    "kochi": KOCHI,
    "cochin": KOCHI,
    "thrissur": THRISSUR,
    "trichur": THRISSUR,
    "palakkad": PALAKKAD,
    "palghat": PALAKKAD,
    "malappuram": _kerala("Malappuram", 11.04, 76.08),
    "kozhikode": KOZHIKODE,
    "calicut": KOZHIKODE,
    "wayanad": WAYANAD,
    "kannur": KANNUR,
    "cannanore": KANNUR,
    "kasaragod": KASARAGOD,
    "kasargod": KASARAGOD,
}
