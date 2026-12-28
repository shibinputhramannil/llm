"""The daily gold and silver rate set by Kerala's gold merchants' association."""

import html
import re

from pydantic import BaseModel

from prices_mcp.fetch import Fetcher, PriceError, Source

SITE_URL = "https://akgsma.com/"
GRAMS_PER_PAVAN = 8


class GoldPrices(BaseModel):
    date: str
    gold_22k_per_gram: float
    gold_22k_per_pavan: float
    gold_18k_per_gram: float | None
    silver_per_gram: float | None
    note: str = "In rupees. One pavan is 8 grams. Making charges and GST are extra."
    sources: list[Source]


def parse_gold(page: str) -> GoldPrices:
    text = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", page)))

    def per_gram(label: str) -> float | None:
        found = re.search(rf"{label} ?\(1gm\) ?- ?₹ ?(\d[\d,.]*)", text)
        return float(found.group(1).replace(",", "")) if found else None

    day = re.search(r"Today's Rate ?\((\d{2})/(\d{2})/(\d{4})\)", text)
    gold = per_gram("22K916")
    if not day or not gold:
        raise PriceError("The gold rate page could not be read. Use web_search.")
    date = f"{day.group(3)}-{day.group(2)}-{day.group(1)}"
    return GoldPrices(
        date=date,
        gold_22k_per_gram=gold,
        gold_22k_per_pavan=gold * GRAMS_PER_PAVAN,
        gold_18k_per_gram=per_gram("18K750"),
        silver_per_gram=per_gram("(?<!Marked )Silver"),
        sources=[
            Source(
                id="akgsma",
                name="All Kerala Gold & Silver Merchants Association",
                url=SITE_URL,
                date=date,
            )
        ],
    )


async def gold_prices(fetcher: Fetcher) -> GoldPrices:
    return parse_gold(await fetcher.get(SITE_URL))
