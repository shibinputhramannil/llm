import asyncio
from collections.abc import Callable
from datetime import date, datetime
from typing import Any

import httpx2
import pytest

from weather_mcp.forecast import (
    IST,
    Forecast,
    WeatherError,
    find_place,
    get_daily_forecast,
    rain_amount,
    rain_likelihood,
    rain_summary,
)
from weather_mcp.places import Place

NOW = datetime(2026, 12, 25, 18, 0, tzinfo=IST)
Handler = Callable[[httpx2.Request], httpx2.Response]


def forecast_body(**hours: tuple[int, float]) -> dict[str, Any]:
    chances, amounts = [0] * 24, [0.0] * 24
    for key, (chance, amount) in hours.items():
        chances[int(key[1:])], amounts[int(key[1:])] = chance, amount
    return {
        "hourly": {"precipitation_probability": chances, "precipitation": amounts},
        "daily": {
            "weather_code": [95],
            "temperature_2m_max": [31.7],
            "temperature_2m_min": [24.1],
            "wind_speed_10m_max": [14.6],
        },
    }


def forecast(handler: Handler, day: date, place: str = "Kozhikode") -> Forecast:
    async def run() -> Forecast:
        async with httpx2.AsyncClient(transport=httpx2.MockTransport(handler)) as client:
            return await get_daily_forecast(client, place, day, "Kerala", NOW)

    return asyncio.run(run())


def lookup(name: str, state: str, results: list[dict[str, Any]]) -> Place:
    async def run() -> Place:
        transport = httpx2.MockTransport(lambda _: httpx2.Response(200, json={"results": results}))
        async with httpx2.AsyncClient(transport=transport) as client:
            return await find_place(client, name, state)

    return asyncio.run(run())


def test_summarises_a_future_day() -> None:
    body = forecast_body(h3=(10, 0.0), h13=(78, 1.5), h17=(60, 1.2))
    result = forecast(lambda _: httpx2.Response(200, json=body), date(2026, 12, 26))
    assert (result.place, result.weekday) == ("Kozhikode", "Saturday")
    assert result.sources[0].url == "https://open-meteo.com/"
    assert result.rain_chance_percent == 78
    assert result.rain_mm == 2.7
    assert result.rain_summary == "Rain is likely: light rain, mainly in the afternoon."
    assert result.rain_chance_percent_by_time == {
        "early_morning": 10,
        "morning": 0,
        "afternoon": 78,
        "evening": 60,
        "night": 0,
    }
    assert result.thunderstorm_expected
    assert result.note is None


def test_today_ignores_hours_that_have_passed() -> None:
    body = forecast_body(h9=(95, 20.0), h19=(30, 0.4))
    result = forecast(lambda _: httpx2.Response(200, json=body), NOW.date())
    assert (result.rain_chance_percent, result.rain_mm) == (30, 0.4)
    assert result.rain_chance_percent_by_time == {"evening": 30, "night": 0}
    assert result.note


@pytest.mark.parametrize("day", [date(2026, 12, 24), date(2027, 1, 2)])
def test_rejects_days_outside_the_forecast(day: date) -> None:
    with pytest.raises(WeatherError, match="2026-12-25 to 2027-01-01"):
        forecast(lambda _: httpx2.Response(500), day)


@pytest.mark.parametrize(
    ("name", "expected"),
    [("Calicut", "Kozhikode"), (" cochin ", "Kochi"), ("Wayanad", "Wayanad (Kalpetta)")],
)
def test_known_names_never_reach_the_geocoder(name: str, expected: str) -> None:
    wrong = [{"name": name, "admin1": "Andaman and Nicobar", "feature_code": "PPL"}]
    assert lookup(name, "Kerala", wrong).name == expected


def test_lookup_skips_other_states_and_airports() -> None:
    def result(state: str, code: str, latitude: float) -> dict[str, Any]:
        return {
            "name": "Munnar",
            "admin1": state,
            "feature_code": code,
            "latitude": latitude,
            "longitude": 77.0,
        }

    results = [
        result("Tamil Nadu", "PPL", 1.0),
        result("Kerala", "AIRP", 2.0),
        result("Kerala", "PPL", 10.09),
    ]
    assert lookup("Munnar", "Kerala", results) == Place("Munnar", "Kerala", 10.09, 77.0)


def test_unknown_place_asks_for_a_nearby_town() -> None:
    with pytest.raises(WeatherError, match="nearby town"):
        lookup("Nowhere", "Kerala", [])


def test_retries_once_after_a_dropped_connection() -> None:
    calls = 0

    def handler(request: httpx2.Request) -> httpx2.Response:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise httpx2.ConnectTimeout("slow")
        return httpx2.Response(200, json=forecast_body())

    assert forecast(handler, date(2026, 12, 26)).rain_summary == "Rain is unlikely."
    assert calls == 2


@pytest.mark.parametrize("response", [httpx2.Response(503), httpx2.Response(200, json={})])
def test_service_failures_are_reported(response: httpx2.Response) -> None:
    with pytest.raises(WeatherError, match="weather service"):
        forecast(lambda _: response, date(2026, 12, 26))


@pytest.mark.parametrize(
    ("chance", "expected"),
    [(19, "unlikely"), (20, "possible"), (50, "likely"), (80, "very likely")],
)
def test_rain_likelihood(chance: int, expected: str) -> None:
    assert rain_likelihood(chance) == expected


@pytest.mark.parametrize(
    ("millimetres", "expected"),
    [(0, "none"), (0.2, "very light"), (2.5, "light"), (15.6, "moderate"), (64.5, "heavy")]
    + [(115.6, "very heavy"), (204.5, "extremely heavy")],
)
def test_rain_amount(millimetres: float, expected: str) -> None:
    assert rain_amount(millimetres) == expected


def test_likely_rain_with_no_measurable_amount_is_not_called_dry() -> None:
    summary = rain_summary(93, 0.0, {"morning": 4, "afternoon": 93, "evening": 90})
    assert summary == (
        "Rain is very likely: only a few drops of rain, mainly in the afternoon and evening."
    )


def test_names_the_right_state_for_a_place_elsewhere() -> None:
    chennai = {"name": "Chennai", "admin1": "Tamil Nadu", "feature_code": "PPLA"}
    with pytest.raises(WeatherError, match="Chennai is in Tamil Nadu, not Kerala"):
        lookup("Chennai", "Kerala", [chennai])
