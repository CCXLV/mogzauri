import json
import math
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
    except (
        urllib.error.URLError,
        TimeoutError,
        json.JSONDecodeError,
        UnicodeDecodeError,
    ) as exc:
        raise RuntimeError(str(exc)) from exc


def get_weather(city: str) -> str:
    """Get the current weather for a city.

    Args:
        city: City name, in English or Georgian, e.g. "Batumi" or "ბათუმი".

    Returns:
        Current temperature, conditions, and wind speed, or an "ERROR:"
        message when the city is missing, not found, or the service is unavailable.
    """
    if not isinstance(city, str):
        return "ERROR: city must be a place name as text"
    name = city.strip()
    if not name:
        return "ERROR: city is empty"
    try:
        latitude, longitude, label = _locate(name)
    except LookupError:
        return f"ERROR: no weather location found for {name}"
    except RuntimeError as exc:
        return f"ERROR: weather lookup failed, the service may be unavailable ({exc})"
    forecast_query = urllib.parse.urlencode(
        {
            "latitude": latitude,
            "longitude": longitude,
            "current": "temperature_2m,weather_code,wind_speed_10m",
        }
    )
    try:
        forecast = _get_json(f"https://api.open-meteo.com/v1/forecast?{forecast_query}")
    except RuntimeError as exc:
        return f"ERROR: weather lookup failed ({exc})"
    if not isinstance(forecast, dict) or not forecast:
        return "ERROR: the weather service returned an empty or invalid response"
    current = forecast.get("current") or {}
    if not isinstance(current, dict):
        return "ERROR: the weather service returned no current conditions"
    temperature = current.get("temperature_2m")
    wind_speed = current.get("wind_speed_10m")
    if temperature is None or wind_speed is None or current.get("weather_code") is None:
        return "ERROR: the weather service returned incomplete current conditions"
    try:
        temperature = float(temperature)
        wind_speed = float(wind_speed)
        code = int(current["weather_code"])
    except (TypeError, ValueError, OverflowError):
        return "ERROR: the weather service returned invalid current conditions"
    if not math.isfinite(temperature) or not math.isfinite(wind_speed):
        return "ERROR: the weather service returned invalid current conditions"
    condition = _WEATHER.get(code, f"code {code}")
    return f"{label}: {temperature:g}°C, {condition}, wind {wind_speed:g} km/h"


def convert_money(amount: float, from_currency: str, to_currency: str) -> str:
    """Convert a positive amount using a live exchange rate.

    Args:
        amount: Positive numeric amount to convert, e.g. 100.
        from_currency: Three-letter ISO currency code, e.g. "USD".
        to_currency: Three-letter ISO currency code, e.g. "GEL".

    Returns:
        The converted amount and rate, or an "ERROR:" message when an
        argument is invalid or the exchange-rate service is unavailable.
    """
    if isinstance(amount, bool) or not isinstance(amount, (int, float)):
        return "ERROR: amount must be a number above 0"
    try:
        amount = float(amount)
    except OverflowError:
        return "ERROR: amount must be a finite number above 0"
    if not math.isfinite(amount) or amount <= 0:
        return "ERROR: amount must be a finite number above 0"
    if not isinstance(from_currency, str) or not isinstance(to_currency, str):
        return "ERROR: currency codes must be 3-letter text, for example USD or GEL"
    source = from_currency.strip().upper()
    target = to_currency.strip().upper()
    if (
        len(source) != 3
        or len(target) != 3
        or not source.isalpha()
        or not target.isalpha()
    ):
        return "ERROR: currency codes must be 3 letters, for example USD or GEL"
    if source == target:
        return f"{amount:g} {source} = {amount:g} {target}"
    try:
        data = _get_json(f"https://open.er-api.com/v6/latest/{source}")
    except RuntimeError as exc:
        return f"ERROR: conversion failed ({exc})"
    if not isinstance(data, dict) or not data:
        return "ERROR: the exchange-rate service returned an empty or invalid response"
    if data.get("result") != "success":
        return f"ERROR: conversion failed ({data.get('error-type', 'unknown')})"
    rates = data.get("rates")
    if not isinstance(rates, dict):
        return "ERROR: the exchange-rate service returned no rates"
    rate = rates.get(target)
    if rate is None:
        return f"ERROR: no rate for {target}"
    try:
        rate = float(rate)
    except (TypeError, ValueError, OverflowError):
        return f"ERROR: the exchange-rate service returned an invalid rate for {target}"
    if not math.isfinite(rate) or rate <= 0:
        return f"ERROR: the exchange-rate service returned an invalid rate for {target}"
    converted = amount * rate
    if not math.isfinite(converted):
        return "ERROR: the converted amount is outside the supported numeric range"
    return f"{amount:g} {source} = {converted:.2f} {target} (rate {rate:.4f})"


def place_info(place: str) -> str:
    """Get a short local guide for a well-known place in Georgia.

    Args:
        place: Place name, in English or Georgian, e.g. "Kazbegi" or "ყაზბეგი".

    Returns:
        A short practical guide, or an "ERROR:" message when the input is
        empty or the place is not in the local guide.
    """
    if not isinstance(place, str):
        return "ERROR: place must be a place name as text"
    if not place.strip():
        return "ERROR: place is empty"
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
    if not isinstance(found, dict) or not found:
        raise RuntimeError("the location service returned an empty or invalid response")
    results = found.get("results") or []
    if not results:
        raise LookupError(name)
    place = results[0]
    try:
        latitude = float(place["latitude"])
        longitude = float(place["longitude"])
    except (KeyError, TypeError, ValueError, OverflowError) as exc:
        raise RuntimeError("the location service returned invalid coordinates") from exc
    if not math.isfinite(latitude) or not math.isfinite(longitude):
        raise RuntimeError("the location service returned invalid coordinates")
    return latitude, longitude, place.get("name", query_name)


def travel_route(origin: str, destination: str) -> str:
    """travel_route: driving distance and time between two places.

    Looks up both places with Open-Meteo geocoding and asks the public OSRM
    router for the fastest car route. Georgian place names such as
    "ყაზბეგი" are accepted. Call this for any "how far" or "how long to get
    there" question instead of guessing.

    Args:
        origin: Where the trip starts, e.g. "Tbilisi" or "თბილისი".
        destination: Where the trip ends, e.g. "Kazbegi".

    Returns:
        One line such as "Tbilisi → Stepantsminda: 155 km by car, about
        2 h 35 min without stops", or a line starting with "ERROR:" when an
        input is empty, a place is not found, the two places are the same,
        there is no road between them, or the network request fails.
    """
    if not isinstance(origin, str) or not isinstance(destination, str):
        return "ERROR: origin and destination must be place names as text"
    start, end = origin.strip(), destination.strip()
    if not start or not end:
        return "ERROR: origin and destination are required. Ask the user where the trip starts and ends."
    try:
        lat1, lon1, label1 = _locate(start)
        lat2, lon2, label2 = _locate(end)
    except LookupError as exc:
        return f"ERROR: no location found for {exc}. Check the spelling or try a nearby town."
    except RuntimeError as exc:
        return f"ERROR: location lookup failed, the service may be unreachable ({exc})"
    if (round(lat1, 3), round(lon1, 3)) == (round(lat2, 3), round(lon2, 3)):
        return f"ERROR: {label1} and {label2} are the same place"
    try:
        data = _get_json(
            f"https://router.project-osrm.org/route/v1/driving/"
            f"{lon1},{lat1};{lon2},{lat2}?overview=false"
        )
    except RuntimeError as exc:
        return f"ERROR: route lookup failed, the service may be unreachable ({exc})"
    routes = data.get("routes") or []
    if data.get("code") != "Ok" or not routes:
        return f"ERROR: no driving route from {label1} to {label2}"
    km = routes[0].get("distance", 0) / 1000
    minutes = round(routes[0].get("duration", 0) / 60)
    if km <= 0:
        return f"ERROR: the route service returned an empty route from {label1} to {label2}"
    hours, rest = divmod(minutes, 60)
    duration = f"{hours} h {rest} min" if hours else f"{rest} min"
    return f"{label1} → {label2}: {km:.0f} km by car, about {duration} without stops"


def georgian_holidays(start_date: str, end_date: str = "") -> str:
    """georgian_holidays: public holidays in Georgia within a date range.

    Reads the official public holiday list for Georgia from the Nager.Date
    API. Call this when the user asks about holidays or names travel dates,
    since banks and offices close and roads get busy on these days.

    Args:
        start_date: First day of the range, in YYYY-MM-DD format.
        end_date: Last day of the range, in YYYY-MM-DD format. Optional;
            when empty, only start_date is checked. The range may not be
            longer than one year.

    Returns:
        Holidays separated by "; ", each as "2026-05-26: დამოუკიდებლობის დღე
        (Independence Day)"; or "No public holidays in Georgia from ... to
        ..."; or a line starting with "ERROR:" when a date is badly
        formatted, the range is too long, or the network request fails.
    """
    if not isinstance(start_date, str) or not isinstance(end_date or "", str):
        return "ERROR: dates must be text in YYYY-MM-DD format, e.g. 2026-05-26"
    end_date = end_date or ""
    try:
        start = date.fromisoformat(start_date.strip())
        end = date.fromisoformat(end_date.strip()) if end_date.strip() else start
    except ValueError:
        return "ERROR: dates must be in YYYY-MM-DD format, e.g. 2026-05-26"
    if end < start:
        start, end = end, start
    if (end - start).days > 366:
        return "ERROR: date range is longer than one year. Ask the user for a shorter range."
    found = []
    for year in range(start.year, end.year + 1):
        try:
            holidays = _get_json(
                f"https://date.nager.at/api/v3/PublicHolidays/{year}/GE"
            )
        except RuntimeError as exc:
            return (
                f"ERROR: holiday lookup failed, the service may be unreachable ({exc})"
            )
        if not isinstance(holidays, list) or not holidays:
            return f"ERROR: the holiday service returned no data for {year}"
        for item in holidays:
            day = date.fromisoformat(item["date"])
            if start <= day <= end:
                found.append(f"{day.isoformat()}: {item['localName']} ({item['name']})")
    if not found:
        return f"No public holidays in Georgia from {start.isoformat()} to {end.isoformat()}"
    return "; ".join(found)
