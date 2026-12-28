import json

import pytest

from prices_mcp.chicken import ALL_DISTRICTS, parse_chicken
from prices_mcp.fetch import PriceError


def rates(**districts: str) -> str:
    return json.dumps([{"dist": name, "rate": rate} for name, rate in districts.items()])


def test_uses_official_district_names() -> None:
    result = parse_chicken(rates(CALICUT="131", TRIVANDRUM="146", MALAPURAM="129", KANNUR="132"))
    assert result.by_district == {
        "Kozhikode": 131,
        "Thiruvananthapuram": 146,
        "Malappuram": 129,
        "Kannur": 132,
    }
    assert (result.lowest, result.highest) == (129, 146)


def test_every_spelling_maps_to_a_real_district() -> None:
    names = "TRIVANDRUM KOLLAM ALAPPUZHA KOTTAYAM ERNAKULAM THRISSUR PALAKKAD MALAPURAM CALICUT"
    result = parse_chicken(rates(**{name: "130" for name in names.split()}))
    assert set(result.by_district) <= set(ALL_DISTRICTS)


def test_names_the_districts_that_have_no_rate() -> None:
    result = parse_chicken(rates(CALICUT="131", IDUKKI="0"))
    assert "Idukki" in result.districts_without_a_rate
    assert "Pathanamthitta" in result.districts_without_a_rate
    assert "Kozhikode" not in result.districts_without_a_rate


def test_says_that_the_rate_is_for_live_birds_and_links_the_source() -> None:
    result = parse_chicken(rates(CALICUT="131"))
    assert "LIVE" in result.unit
    assert result.sources[0].url == "https://keralachicken.org.in/"


@pytest.mark.parametrize("text", ["<html>", "[]", '{"error": 1}', '[{"dist": "CALICUT"}]', "null"])
def test_rejects_an_unusable_reply(text: str) -> None:
    with pytest.raises(PriceError, match="web_search"):
        parse_chicken(text)
