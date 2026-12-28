"""Sea warnings published by the Kerala State Disaster Management Authority (KSDMA)."""

import asyncio
import html
import re
from datetime import date, datetime, timedelta, timezone
from typing import NamedTuple

import httpx2
from pydantic import BaseModel

IST = timezone(timedelta(hours=5, minutes=30))
SITE_URL = "https://sdma.kerala.gov.in/"
FISHERMEN_URL = f"{SITE_URL}fishermen-warning/"
WAVES_URL = f"{SITE_URL}highwave/"
TIMEOUT = httpx2.Timeout(8, connect=3)
ATTEMPTS = 2
# A new notice comes out around noon, so in the morning the latest one is a day old.
MAX_AGE_DAYS = 1


class WarningError(Exception):
    """A lookup failure whose message is written for the calling model."""


class Source(BaseModel):
    id: str
    name: str = "Kerala State Disaster Management Authority"
    url: str
    date: str


class SeaWarnings(BaseModel):
    # Worked out here because the model took "no restriction today" to cover tomorrow as well.
    kerala_coast_on_the_day_asked: str
    fishermen_notice: str
    fishermen_notice_updated: str
    high_wave_notice: str
    high_wave_notice_updated: str | None
    note: str = (
        "Areas such as the Somalia or Oman coast are far from Kerala. No restriction does not "
        "mean that the sea is safe."
    )
    sources: list[Source]


class Notice(NamedTuple):
    text: str
    updated: datetime


def parse_notice(page: str) -> Notice:
    body = re.search(r'<div class="entry-content">(.*?)</div><!-- \.entry-content', page, re.DOTALL)
    updated = re.search(r'article:modified_time" content="([^"]+)"', page)
    if not body or not updated:
        raise WarningError("The official warning page could not be read.")
    # Keep one line per paragraph, so that each date stays with its own areas.
    text = re.sub(r"</p>|<br\s*/?>", "\n", body.group(1))
    text = html.unescape(re.sub(r"<[^>]+>", " ", text))
    lines = [" ".join(line.split()) for line in text.splitlines()]
    try:
        moment = datetime.fromisoformat(updated.group(1)).astimezone(IST)
    except ValueError as error:
        raise WarningError("The official warning page could not be read.") from error
    return Notice("\n".join(line for line in lines if line), moment)


def dates_for_kerala(notice: str) -> list[str]:
    """The dates in the lines that mention Kerala, such as "... ഇന്ന് (25/12/2026) ..."."""
    # A heading such as "26/12/2026:" belongs to the line after it.
    lines = notice.replace(":\n", ": ").splitlines()
    text = "\n".join(line for line in lines if re.search("കേരള|kerala", line, re.IGNORECASE))
    days = set()
    for day, month, year in re.findall(r"(\d{1,2})/(\d{1,2})/(\d{4})", text):
        try:
            days.add(date(int(year), int(month), int(day)).isoformat())
        except ValueError:
            continue
    return sorted(days)


def kerala_status(notice: str, day: date) -> str:
    covered = dates_for_kerala(notice)
    if day.isoformat() in covered:
        return f"The notice covers {day}. Give what its lines about Kerala say for that day."
    latest = f" The latest notice about Kerala is for {covered[-1]}." if covered else ""
    return (
        f"NOT PUBLISHED YET for {day}. Say so first. Do not say that fishing on that day is "
        f"allowed or restricted. A new notice comes out around noon each day.{latest}"
    )


async def fetch_notice(client: httpx2.AsyncClient, url: str) -> Notice:
    for attempt in range(1, ATTEMPTS + 1):
        try:
            response = await client.get(url)
            response.raise_for_status()
            return parse_notice(response.text)
        except httpx2.HTTPError as error:
            if attempt == ATTEMPTS:
                raise WarningError("The official warning page is not available.") from error
    raise AssertionError("unreachable")


async def sea_warnings(client: httpx2.AsyncClient, day: date, now: datetime) -> SeaWarnings:
    fishermen, waves = await asyncio.gather(
        fetch_notice(client, FISHERMEN_URL),
        fetch_notice(client, WAVES_URL),
        return_exceptions=True,
    )
    if isinstance(fishermen, BaseException):
        raise fishermen
    if not fishermen.text:
        raise WarningError("The official warning page shows no notice.")
    if (now.date() - fishermen.updated.date()).days > MAX_AGE_DAYS:
        raise WarningError(
            f"There is no current notice: the last one is from {fishermen.updated:%Y-%m-%d}."
        )
    sources = [
        Source(id="fishermen", url=FISHERMEN_URL, date=fishermen.updated.date().isoformat())
    ]
    if isinstance(waves, WarningError):
        wave_text, wave_updated = "Could not be checked.", None
    elif isinstance(waves, BaseException):
        raise waves
    else:
        nil = waves.text.strip(" .").upper() in ("", "NIL")
        wave_text = "NIL: no high-wave warning is in force." if nil else waves.text
        wave_updated = f"{waves.updated:%Y-%m-%d %I:%M %p}"
        sources.append(Source(id="waves", url=WAVES_URL, date=waves.updated.date().isoformat()))
    return SeaWarnings(
        kerala_coast_on_the_day_asked=kerala_status(fishermen.text, day),
        fishermen_notice=fishermen.text,
        fishermen_notice_updated=f"{fishermen.updated:%Y-%m-%d %I:%M %p}",
        high_wave_notice=wave_text,
        high_wave_notice_updated=wave_updated,
        sources=sources,
    )
