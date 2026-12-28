import asyncio
from datetime import date

import httpx2
import pytest

from prices_mcp.ecostat import (
    RETAIL_URL,
    CommodityPrices,
    DatedPrices,
    Price,
    commodity_prices,
    find,
    parse_prices,
    split_unit,
    words,
)
from prices_mcp.fetch import Fetcher, PriceError

TODAY = date(2026, 12, 25)
HEADER = "Date,Item,Price,Price Unit,Prev Day Price\n"
RETAIL = "\ufeff" + HEADER + (
    "2026-12-24,Tomato  (Kg.),37.00,Rs.,39.14\n"
    "2026-12-24,Chillies green (100gm),8.70,Rs.,-\n"
    "2026-12-24,Egg Hen's (White lagon) (Dozen),87.57,Rs.,87.57\n"
    "2026-12-24,Coconut oil(Loose) (Kg.),281.43,Rs.,281.43\n"
    "2026-12-24,Coconut without husk (Kg.),61.79,Rs.,61.79\n"
    "2026-12-24,Ladies Finger (Kg.),46.21,Rs.,46.21\n"
)
WHOLESALE = HEADER + (
    "2026-12-24,Pepper (Ungarbled) (Quintal),72260.00,Rs.,72000.00\n"
    "2026-12-24,Coconut Oil Cake (Quintal),3650.00,Rs.,3650.00\n"
    "2026-12-24,Coconut With Husk (W H) (1000 Nos),23240.00,Rs.,23240.00\n"
    "2026-12-24,Mystery item,10.00,Rs.,10.00\n"
)


def lookup(item: str, retail: str = RETAIL, wholesale: str = WHOLESALE) -> CommodityPrices:
    def handler(request: httpx2.Request) -> httpx2.Response:
        text = retail if str(request.url) == RETAIL_URL else wholesale
        return httpx2.Response(200, content=text.encode())

    return asyncio.run(commodity_prices(Fetcher(httpx2.MockTransport(handler)), item, TODAY))


def prices(found: DatedPrices | None) -> list[Price]:
    assert found is not None
    return found.prices


def test_gives_the_shop_price_with_the_previous_one() -> None:
    result = lookup("tomatoes")
    [price] = prices(result.retail_shop_prices)
    assert (price.item, price.rupees, price.unit) == ("Tomato", 37.0, "kg")
    assert price.rupees_previous_day == 39.14
    assert result.wholesale_market_prices is None
    assert [source.id for source in result.sources] == ["ecostat-retail"]


@pytest.mark.parametrize(
    ("item", "rupees", "unit"),
    [("black pepper", 722.6, "kg"), ("coconut with husk", 23.24, "piece")],
)
def test_converts_bulk_wholesale_prices(item: str, rupees: float, unit: str) -> None:
    price = prices(lookup(item).wholesale_market_prices)[0]
    assert (price.rupees, price.unit) == (rupees, unit)


@pytest.mark.parametrize(
    ("item", "rupees", "unit"), [("green chilli", 87.0, "kg"), ("egg", 7.3, "piece")]
)
def test_converts_small_retail_quantities(item: str, rupees: float, unit: str) -> None:
    price = prices(lookup(item).retail_shop_prices)[0]
    assert (price.rupees, price.unit) == (rupees, unit)


def test_lists_the_item_before_products_made_from_it() -> None:
    result = lookup("coconut")
    assert [price.item for price in prices(result.retail_shop_prices)] == [
        "Coconut without husk",
        "Coconut oil(Loose)",
    ]
    assert prices(result.wholesale_market_prices)[0].item == "Coconut With Husk (W H)"
    assert "oil" in prices(lookup("coconut oil").retail_shop_prices)[0].item


def test_finds_an_item_under_its_other_name() -> None:
    assert lookup("okra").retail_shop_prices == lookup("ladies finger").retail_shop_prices


def test_offers_the_real_names_when_nothing_matches() -> None:
    with pytest.raises(PriceError, match="web_search.*Tomato") as error:
        lookup("sardine")
    assert "Mystery" not in str(error.value)


@pytest.mark.parametrize("item", ["", "തക്കാളി", "%"])
def test_never_matches_everything(item: str) -> None:
    with pytest.raises(PriceError):
        lookup(item)


def test_each_list_keeps_its_own_date() -> None:
    result = lookup("coconut", wholesale=WHOLESALE.replace("12-24", "12-25"))
    assert result.retail_shop_prices and result.wholesale_market_prices
    assert result.retail_shop_prices.date == "2026-12-24"
    assert result.wholesale_market_prices.date == "2026-12-25"
    assert [source.date for source in result.sources] == ["2026-12-24", "2026-12-25"]


@pytest.mark.parametrize("unusable", [HEADER, RETAIL.replace("2026-12-24", "2026-12-01")])
def test_an_empty_or_old_list_does_not_hide_the_other(unusable: str) -> None:
    result = lookup("coconut", retail=unusable)
    assert result.retail_shop_prices is None
    assert prices(result.wholesale_market_prices)
    with pytest.raises(PriceError, match="no current official price list"):
        lookup("coconut", retail=unusable, wholesale=HEADER)


@pytest.mark.parametrize(
    "text", [HEADER, "<html>busy</html>", HEADER + "today,Tomato (Kg.),1,Rs.,1"]
)
def test_rejects_an_unusable_list(text: str) -> None:
    with pytest.raises(PriceError, match="web_search"):
        parse_prices(text)


def test_reads_units() -> None:
    assert split_unit("Coconut oil(Loose) (Kg.)") == ("Coconut oil(Loose)", "kg", 1)
    assert split_unit("Cotton Yarn-20 (4.54 Kg)") == ("Cotton Yarn-20", "4.54 kg", 1)
    assert split_unit("Tomato") is None


def test_matches_singular_and_plural_words() -> None:
    assert words("Tomatoes, chillies & beans") == words("Tomato chilly bean")
    assert find([], "tomato") == []
