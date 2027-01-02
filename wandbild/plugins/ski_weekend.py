"""Snow depth and weekend forecast for ski areas.

Example Ski areas setting: Beispielberg|47.1|11.2; Musterkogel|47.3|12.1

Weather data by Open-Meteo.com (CC BY 4.0).
"""
import math
import urllib.parse
from datetime import date, timedelta, timezone

from wandbild.kit import Card, Item, NeedsSetup, plugin, text

FORECAST_URL = "https://api.open-meteo.com/v1/forecast"


def _parse_areas(raw: str) -> list[tuple[str, float, float]]:
    if not isinstance(raw, str) or not raw.strip():
        raise NeedsSetup("Enter at least one ski area as Name|latitude|longitude.")
    entries = [part.strip() for part in raw.split(";") if part.strip()]
    if not entries:
        raise NeedsSetup("Enter at least one ski area as Name|latitude|longitude.")
    areas = []
    for entry in entries:
        parts = entry.split("|")
        if len(parts) != 3:
            raise NeedsSetup(f"Ski area '{entry}' must be written as Name|latitude|longitude.")
        name = parts[0].strip()
        if not name:
            raise NeedsSetup(f"Ski area '{entry}' is missing its name.")
        try:
            lat = float(parts[1].strip())
            lon = float(parts[2].strip())
        except ValueError:
            raise NeedsSetup(f"Ski area '{name}' must have numeric latitude and longitude.") from None
        if not (math.isfinite(lat) and math.isfinite(lon)):
            raise NeedsSetup(f"Ski area '{name}' must have valid latitude and longitude.")
        if not -90 <= lat <= 90:
            raise NeedsSetup(f"Latitude for '{name}' must be between -90 and 90.")
        if not -180 <= lon <= 180:
            raise NeedsSetup(f"Longitude for '{name}' must be between -180 and 180.")
        areas.append((name, lat, lon))
    return areas


def _weekend_dates(today: date) -> tuple[date, date]:
    weekday = today.weekday()
    if weekday == 6:
        saturday = today - timedelta(days=1)
    else:
        saturday = today + timedelta(days=5 - weekday)
    return saturday, saturday + timedelta(days=1)


def _degrees(value: float) -> str:
    return f"{round(value)}".replace("-", "−")


def _depth_text(data: dict, home) -> str:
    offset_seconds = data.get("utc_offset_seconds", 0) or 0
    local_now = home.now.astimezone(timezone(timedelta(seconds=offset_seconds)))
    hour_key = local_now.strftime("%Y-%m-%dT%H:00")
    hourly = data.get("hourly") or {}
    times = hourly.get("time") or []
    depths = hourly.get("snow_depth") or []
    if hour_key not in times:
        return ""
    index = times.index(hour_key)
    depth = depths[index] if index < len(depths) else None
    if depth is None:
        return ""
    depth_cm = round(depth * 100)
    return home.say(f"{depth_cm} cm snow", f"{depth_cm} cm Schnee")


def _weekend_note(data: dict, weekend: tuple[date, date], home) -> str:
    daily = data.get("daily") or {}
    times = daily.get("time") or []
    indices = [times.index(day.isoformat()) for day in weekend if day.isoformat() in times]
    if not indices:
        return ""
    snowfall_data = daily.get("snowfall_sum") or []
    high_data = daily.get("temperature_2m_max") or []
    low_data = daily.get("temperature_2m_min") or []
    snowfalls = [snowfall_data[i] for i in indices if i < len(snowfall_data) and snowfall_data[i] is not None]
    highs = [high_data[i] for i in indices if i < len(high_data) and high_data[i] is not None]
    lows = [low_data[i] for i in indices if i < len(low_data) and low_data[i] is not None]
    parts = []
    if snowfalls:
        new_cm = round(sum(snowfalls))
        parts.append(home.say(f"{new_cm} cm new", f"{new_cm} cm neu"))
    if highs and lows:
        high, low = _degrees(max(highs)), _degrees(min(lows))
        parts.append(home.say(f"{high} to {low}°", f"{high} bis {low}°"))
    return ", ".join(parts)


@plugin("ski_weekend", "Ski weekend", about="Snow depth and the weekend forecast at your ski areas", icon="snow",
        every="1h",
        settings=[text("areas", "Ski areas",
                       help="Separated by semicolons, each as Name|latitude|longitude, "
                            "for example Beispielberg|47.1|11.2")],
        sample={"card": Card("Ski weekend", items=[
            Item("Beispielberg", "85 cm snow", "20 cm new, −1 to −6°"),
            Item("Musterkogel", "120 cm snow", "35 cm new, −3 to −9°"),
        ], icon="snow")})
def ski_weekend(settings, home):
    areas = _parse_areas(settings.get("areas", ""))
    weekend = _weekend_dates(home.today)
    items = []
    for name, lat, lon in areas:
        url = FORECAST_URL + "?" + urllib.parse.urlencode({
            "latitude": lat,
            "longitude": lon,
            "hourly": "snow_depth",
            "daily": "snowfall_sum,temperature_2m_max,temperature_2m_min",
            "timezone": "auto",
            "past_days": 1,
            "forecast_days": 10,
        })
        data = home.json(url)
        if isinstance(data, dict) and data.get("error"):
            raise NeedsSetup(f"Open-Meteo could not forecast {name}.")
        if (not isinstance(data, dict) or not isinstance(data.get("daily"), dict) or not data.get("daily")
                or not isinstance(data.get("hourly"), dict) or not data.get("hourly")):
            raise ValueError(f"Open-Meteo answered without a forecast for {name}.")
        items.append(Item(name, _depth_text(data, home), _weekend_note(data, weekend, home)))
    return Card(home.say("Ski weekend", "Skiwochenende"), items=items, icon="snow")
