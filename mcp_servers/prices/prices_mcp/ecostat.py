"""Daily commodity prices from Kerala's Economics & Statistics Department (ECOSTAT)."""

import asyncio
import csv
import io
import re
from datetime import date
from typing import NamedTuple

from pydantic import BaseModel

from prices_mcp.fetch import Fetcher, PriceError, Source

DOWNLOAD_URL = "https://www.ecostat.kerala.gov.in/subset-download/"
RETAIL_URL = f"{DOWNLOAD_URL}475"
WHOLESALE_URL = f"{DOWNLOAD_URL}481"
SITE_URL = "https://www.ecostat.kerala.gov.in/price-bulletin"
MAX_AGE_DAYS = 10
MAX_MATCHES = 10
# Made from the item rather than being the item, so listed last unless asked for.
PRODUCTS = {"oil", "cake", "powder", "seed"}

# The lists' own names, made easier to search and understand.
RENAMES = {
    "Rice(red)open market": "Rice, red,",
    "Rice(white)open mrkt": "Rice, white,",
    "Coriandar": "Coriander",
    "Pepper": "Black pepper",
    "Canegur": "Jaggery (Canegur)",
    "Palmgur": "Palm jaggery (Palmgur)",
    "Chenai": "Elephant yam (Chena)",
    "Colocassia": "Taro (Chembu)",
    "Methy": "Fenugreek (Uluva)",
    "Methi": "Fenugreek (Uluva)",
    "Banana green": "Raw banana (variety not stated)",
    "Plantain green": "Raw plantain (variety not stated)",
    "Ladies Finger": "Okra (Ladies finger)",
    "Gingelly oil": "Sesame oil (Gingelly)",
    "Dhall(Tur)": "Toor dal",
    "BeansNadan(Vallippayar)": "Long beans (Vallipayar)",
    "BeansNadan(Achingapayar)": "Long beans (Achinga payar)",
}


class Price(BaseModel):
    item: str
    rupees: float
    unit: str
    rupees_previous_day: float | None


class DatedPrices(BaseModel):
    date: str
    prices: list[Price]


class CommodityPrices(BaseModel):
    # The two lists are often from different days. None if the item is not in that list.
    retail_shop_prices: DatedPrices | None
    wholesale_market_prices: DatedPrices | None
    note: str = (
        "Averages for the whole of Kerala. People buying at a shop pay the retail price. Farmers "
        "and traders usually mean the wholesale price."
    )
    sources: list[Source]


class PriceList(NamedTuple):
    day: date
    prices: list[Price]


def split_unit(name: str) -> tuple[str, str, float] | None:
    """Split "Pepper (Quintal)" into a name, a simple unit, and how many units the price covers."""
    match = re.fullmatch(r"(.*?)\s*\(([^()]*)\)\s*", name)
    if not match:
        return None
    label, unit = match.group(1), match.group(2).strip(" .").lower()
    if pieces := re.fullmatch(r"(\d+) nos", unit):
        return label, "piece", int(pieces.group(1))
    simple, count = {
        "quintal": ("kg", 100),
        "100gm": ("kg", 0.1),
        "dozen": ("piece", 12),
        "ltr": ("litre", 1),
    }.get(unit, (unit, 1))
    return (label, simple, count) if simple else None


def clean_name(name: str) -> str:
    name = re.sub(r"\s+", " ", name).strip()
    for old, new in RENAMES.items():
        name = name.replace(old, new)
    return name


def parse_prices(text: str) -> PriceList:
    prices, days = [], set()
    try:
        for row in csv.DictReader(io.StringIO(text.lstrip("\ufeff"))):
            parts = split_unit(row["Item"])
            if parts is None:
                continue  # Without a unit the price means nothing.
            name, unit, count = parts
            previous = row["Prev Day Price"]
            prices.append(
                Price(
                    item=clean_name(name),
                    rupees=round(float(row["Price"]) / count, 2),
                    unit=unit,
                    rupees_previous_day=(
                        round(float(previous) / count, 2) if previous not in ("", "-") else None
                    ),
                )
            )
            days.add(date.fromisoformat(row["Date"]))
    except (KeyError, TypeError, ValueError) as error:
        raise PriceError("The official price list could not be read. Use web_search.") from error
    if not prices:
        raise PriceError("The official price list is empty right now. Use web_search.")
    # If the days ever differ, report the oldest rather than overstate how fresh a price is.
    return PriceList(min(days), prices)


def words(text: str) -> list[str]:
    """Lower-case words in a common singular form, so "tomatoes" and "Tomato" match."""
    result = []
    for word in re.findall(r"[a-z]+", text.lower()):
        if word.endswith("ies"):
            word = f"{word[:-3]}y"
        elif word.endswith("oes"):
            word = word[:-2]
        elif word.endswith("s") and not word.endswith("ss"):
            word = word[:-1]
        if word.endswith("i"):
            word = f"{word[:-1]}y"
        if len(word) > 1:
            result.append(word)
    return result


def find(prices: list[Price], query: str) -> list[Price]:
    wanted = words(query)

    def matches(price: Price) -> bool:
        available = words(price.item)
        return all(any(word in other for other in available) for word in wanted)

    def rank(price: Price) -> tuple[bool, bool, int]:
        available = words(price.item)
        return (
            bool(PRODUCTS.intersection(available).difference(wanted)),
            wanted[0] not in available[0],
            len(price.item),
        )

    return sorted((price for price in prices if wanted and matches(price)), key=rank)


async def load_list(fetcher: Fetcher, url: str, today: date) -> PriceList | None:
    """One price list, or None if it is missing, empty or old. The other may still be usable."""
    try:
        found = parse_prices(await fetcher.get(url))
    except PriceError:
        return None
    return found if (today - found.day).days <= MAX_AGE_DAYS else None


def matching(prices: PriceList | None, item: str) -> DatedPrices | None:
    hits = find(prices.prices, item)[:MAX_MATCHES] if prices else []
    return DatedPrices(date=prices.day.isoformat(), prices=hits) if prices and hits else None


async def commodity_prices(fetcher: Fetcher, item: str, today: date) -> CommodityPrices:
    lists = await asyncio.gather(
        load_list(fetcher, RETAIL_URL, today), load_list(fetcher, WHOLESALE_URL, today)
    )
    if not any(lists):
        raise PriceError("There is no current official price list. Use web_search.")
    retail, wholesale = (matching(prices, item) for prices in lists)
    if not retail and not wholesale:
        names = sorted({price.item for prices in lists if prices for price in prices.prices})
        raise PriceError(
            f"'{item}' is not in the official price list. If one of these is the same thing, call "
            f"again with that name; otherwise use web_search. List: {'; '.join(names)}"
        )
    return CommodityPrices(
        retail_shop_prices=retail,
        wholesale_market_prices=wholesale,
        sources=[
            Source(
                id=f"ecostat-{kind}",
                name=f"Kerala Economics & Statistics Department, {kind}",
                url=SITE_URL,
                date=found.date,
            )
            for kind, found in (("retail", retail), ("wholesale", wholesale))
            if found
        ],
    )
