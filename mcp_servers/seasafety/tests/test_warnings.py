import asyncio
from datetime import date, datetime

import httpx2
import pytest

from seasafety_mcp.warnings import (
    FISHERMEN_URL,
    IST,
    WAVES_URL,
    SeaWarnings,
    WarningError,
    dates_for_kerala,
    parse_notice,
    sea_warnings,
)

NOW = datetime(2026, 12, 25, 19, 0, tzinfo=IST)
TODAY, TOMORROW = date(2026, 12, 25), date(2026, 12, 26)


def page(body: str, updated: str = "2026-12-25T07:24:10+00:00") -> str:
    return (
        f'<meta property="article:modified_time" content="{updated}" /><nav>Menu</nav>'
        f'<div class="entry-content">{body}</div><!-- .entry-content --><footer>Office</footer>'
    )


NOTICE = page(
    "<p><strong>കേരള &#8211; കർണാടക തീരങ്ങളിൽ ഇന്ന് (25/12/2026) തടസ്സമില്ല.</strong></p>\n"
    "<p><strong>26/12/2026:</strong> സോമാലിയതീരം</p><div><img src='map.jpeg' /></div><p>&nbsp;</p>"
)
NIL = page("<p><strong>NIL</strong></p>", "2026-12-21T07:49:01+00:00")


def check(
    fishermen: str | int = NOTICE,
    waves: str | int = NIL,
    now: datetime = NOW,
    day: date = TODAY,
) -> SeaWarnings:
    def handler(request: httpx2.Request) -> httpx2.Response:
        reply = {FISHERMEN_URL: fishermen, WAVES_URL: waves}[str(request.url)]
        if isinstance(reply, int):
            return httpx2.Response(reply)
        return httpx2.Response(200, text=reply)

    async def run() -> SeaWarnings:
        async with httpx2.AsyncClient(transport=httpx2.MockTransport(handler)) as client:
            return await sea_warnings(client, day, now)

    return asyncio.run(run())


def test_gives_only_the_notice_with_each_date_beside_its_areas() -> None:
    assert check().fishermen_notice.splitlines() == [
        "കേരള – കർണാടക തീരങ്ങളിൽ ഇന്ന് (25/12/2026) തടസ്സമില്ല.",
        "26/12/2026: സോമാലിയതീരം",
    ]


def test_todays_notice_says_nothing_about_kerala_tomorrow() -> None:
    assert check().kerala_coast_on_the_day_asked.startswith("The notice covers 2026-12-25")
    tomorrow = check(day=TOMORROW).kerala_coast_on_the_day_asked
    assert tomorrow.startswith("NOT PUBLISHED YET for 2026-12-26")
    assert "latest notice about Kerala is for 2026-12-25" in tomorrow


def test_a_warning_for_kerala_on_a_later_day_is_recognised() -> None:
    notice = page("<p><strong>26/12/2026:</strong> തെക്കൻ കേരള തീരത്ത് പോകാൻ പാടില്ല</p>")
    status = check(notice, day=TOMORROW).kerala_coast_on_the_day_asked
    assert status.startswith("The notice covers 2026-12-26")


def test_finds_the_dates_in_the_lines_about_kerala() -> None:
    warned = "25/12/2026:\nകേരള തീരം\n26/12/2026 & 27/12/2026: തെക്കൻ കേരള തീരം\n28/12/2026: ഒമാൻ"
    assert dates_for_kerala(warned) == ["2026-12-25", "2026-12-26", "2026-12-27"]
    assert dates_for_kerala("കേരള തീരം 99/99/2026") == []


def test_says_when_each_notice_was_updated_in_indian_time() -> None:
    result = check()
    assert result.fishermen_notice_updated == "2026-12-25 12:54 PM"
    assert [(source.url, source.date) for source in result.sources] == [
        (FISHERMEN_URL, "2026-12-25"),
        (WAVES_URL, "2026-12-21"),
    ]


def test_explains_a_nil_wave_notice_and_passes_on_a_real_one() -> None:
    assert "no high-wave warning" in check().high_wave_notice
    assert check(waves=page("<p>3.2 മീറ്റർ തിരമാല</p>")).high_wave_notice == "3.2 മീറ്റർ തിരമാല"


def test_never_treats_an_unreadable_wave_page_as_no_warning() -> None:
    for waves in (500, "<html>changed</html>"):
        result = check(waves=waves)
        assert result.high_wave_notice == "Could not be checked."
        assert len(result.sources) == 1


def test_accepts_yesterdays_notice_in_the_morning_but_nothing_older() -> None:
    early = datetime(2026, 12, 26, 4, 0, tzinfo=IST)
    assert check(now=early).sources[0].date == "2026-12-25"
    with pytest.raises(WarningError, match="last one is from 2026-12-25"):
        check(now=datetime(2026, 12, 27, 4, 0, tzinfo=IST))


@pytest.mark.parametrize("fishermen", [500, "<html>changed</html>", page("<p>&nbsp;</p>")])
def test_reports_a_missing_fishermen_notice(fishermen: str | int) -> None:
    with pytest.raises(WarningError):
        check(fishermen=fishermen)


def test_rejects_a_page_with_a_broken_date() -> None:
    with pytest.raises(WarningError):
        parse_notice(page("<p>text</p>", "yesterday"))
