"""Record the public sites again: python -m evals.record

The expected answers in cases/ must then be updated to match.
"""

import asyncio
import json
from datetime import datetime, timedelta, timezone

import httpx2
import prices_mcp.server as prices
import seasafety_mcp.server as seasafety
import weather_mcp.server as weather
from mcp.server.fastmcp.exceptions import ToolError
from weather_mcp.places import KNOWN_PLACES

from evals.world import HTTP_FILE, install

IST = timezone(timedelta(hours=5, minutes=30))
DAYS = 4
OTHER_PLACES = [("Munnar", "Kerala"), ("Ooty", "Tamil Nadu"), ("Chennai", "Tamil Nadu")]


class RecordingTransport(httpx2.AsyncBaseTransport):
    def __init__(self) -> None:
        self._real = httpx2.AsyncHTTPTransport()
        self.pages: dict[str, str] = {}

    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        response = await self._real.handle_async_request(request)
        await response.aread()
        if response.status_code == 200:
            self.pages[str(request.url)] = response.text
        return response


async def main() -> None:
    now = datetime.now(IST).replace(microsecond=0)
    transport = RecordingTransport()
    install(now, transport)
    await prices.get_chicken_price()
    await prices.get_gold_price()
    await prices.get_commodity_price("tomato")
    try:
        await seasafety.get_sea_warnings(now.date())
    except ToolError as error:
        print("Sea warnings:", error)
    gate = asyncio.Semaphore(4)

    async def forecast(place: str, state: str, offset: int) -> None:
        async with gate:
            await weather.get_forecast(place, now.date() + timedelta(days=offset), state)

    places = [*((name, "Kerala") for name in KNOWN_PLACES), *OTHER_PLACES]
    await asyncio.gather(
        *(forecast(place, state, offset) for place, state in places for offset in range(DAYS))
    )
    recording = {"recorded_at": now.isoformat(), "pages": dict(sorted(transport.pages.items()))}
    HTTP_FILE.write_text(
        json.dumps(recording, ensure_ascii=False, indent=1) + "\n", "utf-8", newline="\n"
    )
    print(f"Recorded {len(transport.pages)} replies at {now}")


if __name__ == "__main__":
    asyncio.run(main())
