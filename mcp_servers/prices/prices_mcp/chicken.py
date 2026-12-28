"""Live broiler rates from Kerala Chicken, run by the state's Kudumbashree mission."""

import json

from pydantic import BaseModel

from prices_mcp.fetch import Fetcher, PriceError, Source

RATES_URL = "https://keralachicken.org.in/keralachicken/api/chick/todaysRate"
SITE_URL = "https://keralachicken.org.in/"
ALL_DISTRICTS = (
    "Thiruvananthapuram Kollam Pathanamthitta Alappuzha Kottayam Idukki Ernakulam Thrissur "
    "Palakkad Malappuram Kozhikode Wayanad Kannur Kasaragod"
).split()
# Spellings used by the site.
SPELLINGS = {
    "Trivandrum": "Thiruvananthapuram",
    "Malapuram": "Malappuram",
    "Calicut": "Kozhikode",
    "Kozhikkode": "Kozhikode",
}


class ChickenPrices(BaseModel):
    unit: str = "rupees per kg of LIVE bird, not dressed meat"
    lowest: float
    highest: float
    by_district: dict[str, float]
    districts_without_a_rate: list[str]
    note: str = (
        "Today's rate at Kudumbashree Kerala Chicken outlets. The site gives no date or time for "
        "it. Private shops can differ, and dressed meat costs more per kg."
    )
    sources: list[Source] = [
        Source(id="kerala-chicken", name="Kerala Chicken (Kudumbashree)", url=SITE_URL)
    ]


def parse_chicken(text: str) -> ChickenPrices:
    rates: dict[str, float] = {}
    try:
        for row in json.loads(text):
            district = str(row["dist"]).strip().title()
            rate = float(row["rate"])
            if rate > 0:
                rates[SPELLINGS.get(district, district)] = rate
    except (ValueError, KeyError, TypeError) as error:
        raise PriceError("Kerala Chicken sent an unexpected reply. Use web_search.") from error
    if not rates:
        raise PriceError("Kerala Chicken shows no rates right now. Use web_search.")
    return ChickenPrices(
        lowest=min(rates.values()),
        highest=max(rates.values()),
        by_district=rates,
        districts_without_a_rate=[name for name in ALL_DISTRICTS if name not in rates],
    )


async def chicken_prices(fetcher: Fetcher) -> ChickenPrices:
    return parse_chicken(await fetcher.get(RATES_URL))
