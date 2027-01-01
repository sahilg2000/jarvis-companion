import os
import re
import urllib.parse
import requests
from phrases import WEATHER_WORDS

GEOCODING_URL = os.getenv(
    "OPEN_METEO_GEOCODING_URL",
    "https://geocoding-api.open-meteo.com/v1/search",
).strip().rstrip("/")

FORECAST_URL = os.getenv(
    "OPEN_METEO_FORECAST_URL",
    "https://api.open-meteo.com/v1/forecast",
).strip().rstrip("/")

_PLACE_RE = re.compile(
    r"\bin\s+([a-zA-Z\s,.-]+?)"
    r"(?:\s+(?:right\s+now|now|today|tomorrow|tonight|currently|outside)|\?|$)"
)


def _geocode(place: str) -> dict | None:
    geo = requests.get(
        f"{GEOCODING_URL}?name={urllib.parse.quote(place)}&count=1",
        timeout=5,
    ).json()
    results = geo.get("results")
    return results[0] if results else None


def get_weather(place: str, query: str = "") -> str:
    try:
        loc = _geocode(place)
        if not loc:
            return f"I couldn't find weather data for {place}."

        name = loc["name"]
        base = (
            f"{FORECAST_URL}"
            f"?latitude={loc['latitude']}&longitude={loc['longitude']}"
            f"&temperature_unit=celsius&timezone=auto"
        )

        if any(w in query for w in WEATHER_WORDS["tomorrow"]):
            d = requests.get(
                f"{base}&daily=temperature_2m_max,temperature_2m_min,"
                "precipitation_probability_max,wind_speed_10m_max&forecast_days=2",
                timeout=5,
            ).json()["daily"]
            high, low = d["temperature_2m_max"][1], d["temperature_2m_min"][1]
            rain, wind = d["precipitation_probability_max"][1], d["wind_speed_10m_max"][1]

            if any(w in query for w in WEATHER_WORDS["rain"]):
                return f"Tomorrow in {name}, there's a {rain} percent chance of rain, with a high of {high} and low of {low} degrees Celsius."
            if any(w in query for w in WEATHER_WORDS["temp"]):
                return f"Tomorrow in {name}, the high is {high} and the low is {low} degrees Celsius."
            if any(w in query for w in WEATHER_WORDS["wind"]):
                return f"Tomorrow in {name}, wind is up to {wind} kilometers per hour."
            return (
                f"Tomorrow in {name}, expect a high of {high} and low of {low} degrees Celsius, "
                f"{rain} percent chance of rain, and wind up to {wind} kilometers per hour."
            )

        c = requests.get(
            f"{base}&current=temperature_2m,relative_humidity_2m,precipitation_probability,wind_speed_10m",
            timeout=5,
        ).json()["current"]
        temp, hum = c["temperature_2m"], c["relative_humidity_2m"]
        rain, wind = c["precipitation_probability"], c["wind_speed_10m"]

        if any(w in query for w in WEATHER_WORDS["rain"]):
            return f"In {name} right now, there's a {rain} percent chance of rain at {temp} degrees Celsius."
        if any(w in query for w in WEATHER_WORDS["temp"]):
            return f"In {name} right now, it's {temp} degrees Celsius."
        if any(w in query for w in WEATHER_WORDS["wind"]):
            return f"In {name} right now, wind is {wind} kilometers per hour."
        if any(w in query for w in WEATHER_WORDS["humidity"]):
            return f"In {name} right now, humidity is {hum} percent."
        return (
            f"In {name}, it's currently {temp} degrees Celsius, "
            f"{rain} percent chance of rain, and wind at {wind} kilometers per hour."
        )
    except Exception:
        return ""


def handle_weather(lower: str, default_place: str = "Milpitas") -> str | None:
    if not any(k in lower for k in WEATHER_WORDS["any"]):
        return None
    m = _PLACE_RE.search(lower)
    place = m.group(1).strip() if m else default_place
    return get_weather(place, lower) or None
