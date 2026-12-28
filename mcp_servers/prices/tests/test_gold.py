import pytest

from prices_mcp.fetch import PriceError
from prices_mcp.gold import parse_gold

PAGE = """
<h3>Today&#39;s Rate (25/12/2026)</h3>
<li><b>22K916 (1gm)</b> - &#8377; 11,665</li><li>18K750 (1gm) - ₹ 9545</li>
<li>Silver (1gm) - ₹ 165</li><li>Marked Silver (1gm) - ₹ 170</li>
"""


def test_reads_the_rates_and_their_date() -> None:
    result = parse_gold(PAGE)
    assert result.date == "2026-12-25"
    assert result.gold_22k_per_gram == 11665
    assert result.gold_22k_per_pavan == 93320
    assert (result.gold_18k_per_gram, result.silver_per_gram) == (9545, 165)
    assert result.sources[0].date == "2026-12-25"


def test_does_not_confuse_the_two_silver_rates() -> None:
    swapped = PAGE.replace("Silver (1gm) - ₹ 165", "").replace("<li></li>", "")
    assert parse_gold(swapped).silver_per_gram is None


@pytest.mark.parametrize("page", ["", PAGE.replace("22K916", "22K"), PAGE.replace("Rate", "Price")])
def test_rejects_a_page_without_a_dated_gold_rate(page: str) -> None:
    with pytest.raises(PriceError, match="web_search"):
        parse_gold(page)
