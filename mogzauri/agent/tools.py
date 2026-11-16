import json
from datetime import date
import urllib.error
import urllib.parse
import urllib.request

_WEATHER = {
    0: "clear",
    1: "mainly clear",
    2: "partly cloudy",
    3: "overcast",
    45: "fog",
    48: "rime fog",
    51: "light drizzle",
    61: "light rain",
    63: "rain",
    65: "heavy rain",
    71: "light snow",
    73: "snow",
    75: "heavy snow",
    80: "rain showers",
    95: "thunderstorm",
}

_PLACES = {
    "tbilisi": "Capital. Walk the Old Town, sulfur baths, Narikala, and Rustaveli. Metro and buses cover the center. Base for day trips to Mtskheta.",
    "batumi": "Black Sea city. Boulevard, beach, and the botanical garden. Humid and rainy. Good food and a relaxed evening scene.",
    "kazbegi": "Also called Stepantsminda. Gergeti Trinity Church above the town, with Kazbek behind it. Mountain weather changes fast; the Military Highway can close in snow.",
    "mestia": "Main town in Svaneti. Stone towers, and the trailhead for hikes toward Ushguli. Reach it by road from Zugdidi or by a short flight.",
    "kutaisi": "Second city, west of Tbilisi. Nearby: Bagrati Cathedral, Gelati Monastery, and the Prometheus Cave. Easy stop between Tbilisi and Batumi.",
    "mtskheta": "Ancient capital, about 20 minutes from Tbilisi. Svetitskhoveli Cathedral and Jvari Monastery on the hill.",
    "sighnaghi": "Hill town in Kakheti wine country. City wall views and nearby wineries. Easy day trip from Tbilisi.",
    "borjomi": "Spa town in a forested gorge. Mineral water park and the start of the road toward Bakuriani.",
}

_ALIASES = {
    "თბილისი": "tbilisi",
    "ბათუმი": "batumi",
    "ყაზბეგი": "kazbegi",
    "სტეფანწმინდა": "kazbegi",
    "stepantsminda": "kazbegi",
    "მესტია": "mestia",
    "ქუთაისი": "kutaisi",
    "მცხეთა": "mtskheta",
    "სიღნაღი": "sighnaghi",
    "ბორჯომი": "borjomi",
}


def _get_json(url: str) -> dict:
    request = urllib.request.Request(url, headers={"User-Agent": "mogzauri/0.1"})
    try:
        with urllib.request.urlopen(request, timeout=8) as response:
            return json.load(response)
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        raise RuntimeError(str(exc)) from exc


def get_weather(city: str) -> str:
    """Current weather for a city. Call this for any weather question instead of guessing."""
    name = city.strip()
    if not name:
        return "ERROR: city is empty"
    query = urllib.parse.urlencode({"name": name, "count": 1})
    try:
        found = _get_json(f"https://geocoding-api.open-meteo.com/v1/search?{query}")
    except RuntimeError as exc:
        return f"ERROR: weather lookup failed ({exc})"
    results = found.get("results") or []
    if not results:
        return f"ERROR: no weather location found for {name}"
    place = results[0]
    forecast_query = urllib.parse.urlencode(
        {
            "latitude": place["latitude"],
            "longitude": place["longitude"],
            "current": "temperature_2m,weather_code,wind_speed_10m",
        }
    )
    try:
        forecast = _get_json(f"https://api.open-meteo.com/v1/forecast?{forecast_query}")
    except RuntimeError as exc:
        return f"ERROR: weather lookup failed ({exc})"
    current = forecast.get("current") or {}
    code = int(current.get("weather_code", -1))
    condition = _WEATHER.get(code, f"code {code}")
    label = place.get("name", name)
    country = place.get("country")
    where = f"{label}, {country}" if country else label
    return (
        f"{where}: {current.get('temperature_2m')}°C, {condition}, "
        f"wind {current.get('wind_speed_10m')} km/h"
    )


def convert_money(amount: float, from_currency: str, to_currency: str) -> str:
    """Convert money with a live rate. Use ISO codes such as USD, EUR, or GEL. Call this instead of guessing a rate."""
    source = from_currency.strip().upper()
    target = to_currency.strip().upper()
    if len(source) != 3 or len(target) != 3 or not source.isalpha() or not target.isalpha():
        return "ERROR: currency codes must be 3 letters, for example USD or GEL"
    if source == target:
        return f"{amount:g} {source} = {amount:g} {target}"
    try:
        data = _get_json(f"https://open.er-api.com/v6/latest/{source}")
    except RuntimeError as exc:
        return f"ERROR: conversion failed ({exc})"
    if data.get("result") != "success":
        return f"ERROR: conversion failed ({data.get('error-type', 'unknown')})"
    rate = (data.get("rates") or {}).get(target)
    if rate is None:
        return f"ERROR: no rate for {target}"
    converted = amount * float(rate)
    return f"{amount:g} {source} = {converted:.2f} {target} (rate {float(rate):.4f})"


def place_info(place: str) -> str:
    """Short local guide for a well-known place in Georgia. Use this before describing that place."""
    key = place.strip().casefold()
    key = _ALIASES.get(key, key)
    note = _PLACES.get(key)
    if note is None:
        known = ", ".join(sorted(_PLACES))
        return f"ERROR: no local guide entry for {place.strip()}. Known places: {known}"
    return f"{key.title()}: {note}"



_GEOCODE_NAMES = {
    "kazbegi": "Stepantsminda",
    "ყაზბეგი": "Stepantsminda",
    "სტეფანწმინდა": "Stepantsminda",
    "თბილისი": "Tbilisi",
    "ბათუმი": "Batumi",
    "მესტია": "Mestia",
    "ქუთაისი": "Kutaisi",
    "მცხეთა": "Mtskheta",
    "სიღნაღი": "Sighnaghi",
    "ბორჯომი": "Borjomi",
    "უშგული": "Ushguli",
    "ზუგდიდი": "Zugdidi",
    "გუდაური": "Gudauri",
    "ბაკურიანი": "Bakuriani",
    "თელავი": "Telavi",
}


def _locate(name: str) -> tuple[float, float, str]:
    query_name = _GEOCODE_NAMES.get(name.casefold(), name)
    query = urllib.parse.urlencode({"name": query_name, "count": 1})
    found = _get_json(f"https://geocoding-api.open-meteo.com/v1/search?{query}")
    results = found.get("results") or []
    if not results:
        raise LookupError(name)
    place = results[0]
    return place["latitude"], place["longitude"], place.get("name", query_name)


def travel_route(origin: str, destination: str) -> str:
    """Driving distance and time between two places. Call this for any 'how far / how long to get there' question instead of guessing."""
    start, end = origin.strip(), destination.strip()
    if not start or not end:
        return "ERROR: origin and destination are required"
    try:
        lat1, lon1, label1 = _locate(start)
        lat2, lon2, label2 = _locate(end)
    except LookupError as exc:
        return f"ERROR: no location found for {exc}"
    except RuntimeError as exc:
        return f"ERROR: location lookup failed ({exc})"
    try:
        data = _get_json(
            f"https://router.project-osrm.org/route/v1/driving/"
            f"{lon1},{lat1};{lon2},{lat2}?overview=false"
        )
    except RuntimeError as exc:
        return f"ERROR: route lookup failed ({exc})"
    routes = data.get("routes") or []
    if data.get("code") != "Ok" or not routes:
        return f"ERROR: no driving route from {label1} to {label2}"
    km = routes[0]["distance"] / 1000
    minutes = round(routes[0]["duration"] / 60)
    hours, rest = divmod(minutes, 60)
    duration = f"{hours} h {rest} min" if hours else f"{rest} min"
    return f"{label1} → {label2}: {km:.0f} km by car, about {duration} without stops"


def georgian_holidays(start_date: str, end_date: str = "") -> str:
    """Public holidays in Georgia between two dates (YYYY-MM-DD). Call this when the user asks about holidays or about specific travel dates."""
    try:
        start = date.fromisoformat(start_date.strip())
        end = date.fromisoformat(end_date.strip()) if end_date.strip() else start
    except ValueError:
        return "ERROR: dates must look like 2026-05-26"
    if end < start:
        start, end = end, start
    if (end - start).days > 366:
        return "ERROR: date range is longer than one year"
    found = []
    for year in range(start.year, end.year + 1):
        try:
            holidays = _get_json(f"https://date.nager.at/api/v3/PublicHolidays/{year}/GE")
        except RuntimeError as exc:
            return f"ERROR: holiday lookup failed ({exc})"
        for item in holidays:
            day = date.fromisoformat(item["date"])
            if start <= day <= end:
                found.append(f"{day.isoformat()}: {item['localName']} ({item['name']})")
    if not found:
        return f"No public holidays in Georgia from {start.isoformat()} to {end.isoformat()}"
    return "; ".join(found)
