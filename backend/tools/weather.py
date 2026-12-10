"""Current weather from Open-Meteo (keyless public API). This is the one external API the brief requires.

Two requests per call: geocode the place name, then fetch current conditions. An unknown place raises
ValueError. Network failures raise RuntimeError. The registry turns both into a visible error card.
"""

from __future__ import annotations

from typing import Any

import httpx

from backend.tools.registry import ToolSpec

GEOCODE_URL = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
TIMEOUT_S = 8.0

WMO = {
    0: "clear sky",
    1: "mainly clear",
    2: "partly cloudy",
    3: "overcast",
    45: "fog",
    48: "rime fog",
    51: "light drizzle",
    53: "drizzle",
    55: "dense drizzle",
    61: "light rain",
    63: "rain",
    65: "heavy rain",
    71: "light snow",
    73: "snow",
    75: "heavy snow",
    80: "rain showers",
    81: "rain showers",
    82: "violent rain showers",
    95: "thunderstorm",
}


async def _get(http: httpx.AsyncClient, url: str, params: dict[str, Any]) -> dict[str, Any]:
    try:
        response = await http.get(url, params=params, timeout=TIMEOUT_S)
        response.raise_for_status()
        return response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise RuntimeError("Weather service unavailable: " + type(exc).__name__) from exc


async def get_weather(city: str, client: httpx.AsyncClient | None = None) -> dict[str, Any]:
    if not city or not city.strip():
        raise ValueError("city must be a non-empty place name")
    owns = client is None
    http = client or httpx.AsyncClient()
    try:
        geo = await _get(http, GEOCODE_URL, {"name": city.strip(), "count": 1})
        places = geo.get("results") or []
        if not places:
            raise ValueError("No place found named '" + city + "'. Try a larger city or add the country.")
        place = places[0]
        data = await _get(
            http,
            FORECAST_URL,
            {
                "latitude": place["latitude"],
                "longitude": place["longitude"],
                "current": "temperature_2m,relative_humidity_2m,wind_speed_10m,weather_code",
                "timezone": "auto",
            },
        )
    finally:
        if owns:
            await http.aclose()
    current = data.get("current") or {}
    code = int(current.get("weather_code", -1))
    return {
        "place": place.get("name", city),
        "country": place.get("country", ""),
        "temperature_c": current.get("temperature_2m"),
        "humidity_pct": current.get("relative_humidity_2m"),
        "wind_kmh": current.get("wind_speed_10m"),
        "conditions": WMO.get(code, "unknown"),
        "observed_at": current.get("time"),
        "source": "Open-Meteo",
    }


WEATHER_TOOL = ToolSpec(
    name="get_weather",
    description="Get the current weather for a city or place name from a live external API.",
    parameters={
        "type": "object",
        "properties": {"city": {"type": "string", "description": "City or place name, e.g. Berlin"}},
        "required": ["city"],
    },
    fn=get_weather,
)
