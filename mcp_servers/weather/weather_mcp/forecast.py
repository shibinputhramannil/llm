"""Place lookup and daily forecasts from Open-Meteo."""

from datetime import date, datetime, timedelta, timezone
from typing import Any

import httpx2
from pydantic import BaseModel

from weather_mcp.places import KNOWN_PLACES, Place

GEOCODING_URL = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
IST = timezone(timedelta(hours=5, minutes=30))
MAX_DAYS_AHEAD = 7
ATTEMPTS = 4
# The free service sometimes drops a connection, so give up on one quickly and retry.
TIMEOUT = httpx2.Timeout(4, connect=1.5)

# Start and end hour of each part of the day.
PARTS_OF_DAY = {
    "early_morning": (0, 6),
    "morning": (6, 12),
    "afternoon": (12, 16),
    "evening": (16, 20),
    "night": (20, 24),
}


class WeatherError(Exception):
    """A lookup failure whose message is written for the calling model."""


class Source(BaseModel):
    id: str
    name: str
    url: str


class Forecast(BaseModel):
    place: str
    state: str
    date: str
    weekday: str
    # Plain-language rain forecast. It settles cases such as "93% chance, 0.0 mm".
    rain_summary: str
    rain_chance_percent: int
    rain_mm: float
    rain_chance_percent_by_time: dict[str, int]
    thunderstorm_expected: bool
    temperature_min_c: float
    temperature_max_c: float
    wind_max_kmh: float
    note: str | None = None
    sources: list[Source] = [
        Source(id="open-meteo", name="Open-Meteo.com", url="https://open-meteo.com/")
    ]


def rain_likelihood(chance: int) -> str:
    if chance < 20:
        return "unlikely"
    if chance < 50:
        return "possible"
    if chance < 80:
        return "likely"
    return "very likely"


def rain_amount(millimetres: float) -> str:
    """Daily rainfall in the India Meteorological Department's categories."""
    if millimetres < 0.1:
        return "none"
    if millimetres < 2.5:
        return "very light"
    if millimetres < 15.6:
        return "light"
    if millimetres < 64.5:
        return "moderate"
    if millimetres < 115.6:
        return "heavy"
    if millimetres < 204.5:
        return "very heavy"
    return "extremely heavy"


def rain_summary(chance: int, millimetres: float, by_time: dict[str, int]) -> str:
    likelihood = rain_likelihood(chance)
    if chance < 20:
        return f"Rain is {likelihood}."
    amount = rain_amount(millimetres)
    if amount == "none":
        amount = "only a few drops of"
    times = [part.replace("_", " ") for part, value in by_time.items() if value >= chance * 0.8]
    return f"Rain is {likelihood}: {amount} rain, mainly in the {' and '.join(times)}."


async def _get(client: httpx2.AsyncClient, url: str, params: dict[str, Any]) -> dict[str, Any]:
    for attempt in range(1, ATTEMPTS + 1):
        try:
            response = await client.get(url, params=params)
            response.raise_for_status()
            body = response.json()
        except (httpx2.HTTPError, ValueError) as error:
            if attempt == ATTEMPTS:
                raise WeatherError("The weather service is not available right now.") from error
        else:
            if isinstance(body, dict):
                return body
    raise WeatherError("The weather service sent an unexpected reply.")


async def find_place(client: httpx2.AsyncClient, name: str, state: str) -> Place:
    query, wanted_state = name.strip(), state.strip().casefold()
    if wanted_state == "kerala" and (known := KNOWN_PLACES.get(query.casefold())):
        return known
    body = await _get(client, GEOCODING_URL, {"name": query, "count": 50, "countryCode": "IN"})
    # PPL* are towns and villages; this skips airports, rivers and hills.
    towns = [
        result
        for result in body.get("results") or []
        if str(result.get("feature_code", "")).startswith("PPL") and result.get("admin1")
    ]
    for result in towns:
        if result["admin1"].casefold() == wanted_state:
            return Place(result["name"], result["admin1"], result["latitude"], result["longitude"])
    # Results are ordered by relevance, so the first one is the best-known place of that name.
    if towns and towns[0]["name"].casefold() == query.casefold():
        raise WeatherError(
            f"{query} is in {towns[0]['admin1']}, not {state}. Call again with that state if it "
            "is the place the user meant."
        )
    raise WeatherError(
        f"No town called '{query}' was found in {state}. Ask the user for a nearby town."
    )


async def get_daily_forecast(
    client: httpx2.AsyncClient, place: str, day: date, state: str, now: datetime
) -> Forecast:
    today = now.astimezone(IST).date()
    if not today <= day <= today + timedelta(days=MAX_DAYS_AHEAD):
        raise WeatherError(
            f"Forecasts cover {today} to {today + timedelta(days=MAX_DAYS_AHEAD)} only."
        )
    found = await find_place(client, place, state)
    body = await _get(
        client,
        FORECAST_URL,
        {
            "latitude": found.latitude,
            "longitude": found.longitude,
            "timezone": "Asia/Kolkata",
            "start_date": day.isoformat(),
            "end_date": day.isoformat(),
            "daily": "weather_code,temperature_2m_max,temperature_2m_min,wind_speed_10m_max",
            "hourly": "precipitation_probability,precipitation",
        },
    )
    try:
        # For today, only count the hours that are still to come.
        first_hour = now.astimezone(IST).hour if day == today else 0
        chances: list[int] = body["hourly"]["precipitation_probability"]
        amounts: list[float] = body["hourly"]["precipitation"]
        daily = body["daily"]
        chance = max(chances[first_hour:24])
        millimetres = round(sum(amounts[first_hour:24]), 1)
        by_time = {
            part: max(chances[max(start, first_hour) : end])
            for part, (start, end) in PARTS_OF_DAY.items()
            if end > first_hour
        }
        return Forecast(
            place=found.name,
            state=found.state,
            date=day.isoformat(),
            weekday=f"{day:%A}",
            rain_summary=rain_summary(chance, millimetres, by_time),
            rain_chance_percent=chance,
            rain_mm=millimetres,
            rain_chance_percent_by_time=by_time,
            thunderstorm_expected=daily["weather_code"][0] >= 95,
            temperature_min_c=daily["temperature_2m_min"][0],
            temperature_max_c=daily["temperature_2m_max"][0],
            wind_max_kmh=daily["wind_speed_10m_max"][0],
            note="Rain figures cover the rest of today only." if day == today else None,
        )
    except (KeyError, IndexError, TypeError, ValueError) as error:
        raise WeatherError("The weather service sent an incomplete forecast.") from error
