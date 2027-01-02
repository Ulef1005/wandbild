"""The next good hours outside, from Open-Meteo: free, without an account."""
from datetime import datetime, timedelta, timezone
import math
import urllib.parse

from wandbild.kit import Card, Item, NeedsSetup, number, plugin, text

_FORECAST_KEYS = ("time", "temperature_2m", "precipitation_probability", "wind_speed_10m", "is_day")


@plugin("outdoor_window", "Outdoor window", about="The next good hours outside, from Open-Meteo", icon="sun",
        every="1h",
        settings=[text("place", "Town", help="For example Vienna, or Salem, Oregon. Weather data by Open-Meteo.com"),
                  number("rain", "Rain at most (%)", default=20, low=0, high=100),
                  number("wind", "Wind at most (km/h)", default=25, low=0, high=120),
                  number("cold", "Coolest (°C)", default=5, low=-20, high=40),
                  number("warm", "Warmest (°C)", default=25, low=-20, high=45)],
        sample={"card": Card("Example town", text="Good window today · Open-Meteo",
                             items=[Item("14:00 to 17:00", note="18° to 21°")], icon="sun")})
def outdoor_window(settings, home):
    name, _, region = settings["place"].partition(",")
    found_data = home.json("https://geocoding-api.open-meteo.com/v1/search?" + urllib.parse.urlencode(
        {"name": name.strip(), "count": 10, "language": home.language}))
    if not isinstance(found_data, dict):
        raise NeedsSetup("The weather service sent an unexpected answer.")
    results = found_data.get("results")
    if results is None:
        results = []
    if not isinstance(results, list):
        raise NeedsSetup("The weather service sent an unexpected answer.")
    region = region.strip().casefold()
    place = next((
        item for item in results
        if isinstance(item, dict) and (
            not region or region in {
                item[key].strip().casefold()
                for key in ("admin1", "country", "country_code")
                if isinstance(item.get(key), str) and item[key].strip()
            }
        )
    ), None)
    if not place:
        raise NeedsSetup("This town was not found.")
    lat = place.get("latitude")
    lon = place.get("longitude")
    if not _is_number(lat) or not _is_number(lon):
        raise NeedsSetup("The weather service did not return coordinates for this town.")
    title = place.get("name") if isinstance(place.get("name"), str) and place.get("name").strip() else settings["place"]

    data = home.json("https://api.open-meteo.com/v1/forecast?" + urllib.parse.urlencode({
        "latitude": lat,
        "longitude": lon,
        "hourly": "temperature_2m,precipitation_probability,wind_speed_10m,is_day",
        "timezone": "auto",
        "forecast_days": 2,
        "wind_speed_unit": "kmh",
    }))
    if not isinstance(data, dict):
        raise NeedsSetup("The forecast has an unexpected format.")
    offset = data.get("utc_offset_seconds")
    if isinstance(offset, bool) or not isinstance(offset, int):
        raise NeedsSetup("The forecast is missing the time offset.")
    try:
        place_tz = timezone(timedelta(seconds=offset))
    except (ValueError, OverflowError):
        raise NeedsSetup("The forecast has an invalid time offset.") from None
    place_now = home.now.astimezone().astimezone(place_tz)
    place_today = place_now.date()

    hourly = data.get("hourly")
    if not isinstance(hourly, dict):
        raise NeedsSetup("The forecast is missing hourly data.")
    lists = []
    for key in _FORECAST_KEYS:
        values = hourly.get(key)
        if not isinstance(values, list):
            raise NeedsSetup("The forecast is missing hourly data.")
        lists.append(values)
    times, temps, rains, winds, is_days = lists
    if not times or not (len(times) == len(temps) == len(rains) == len(winds) == len(is_days)):
        raise NeedsSetup("The forecast is incomplete.")
    if not all(isinstance(entry, str) for entry in times):
        raise NeedsSetup("The forecast has an unreadable time.")
    if not (all(_is_number(v) for v in temps) and all(_is_number(v) for v in rains) and all(_is_number(v) for v in winds)):
        raise NeedsSetup("The forecast sent an invalid number.")
    if not all(not isinstance(v, bool) and isinstance(v, int) and v in (0, 1) for v in is_days):
        raise NeedsSetup("The forecast sent an invalid daylight flag.")

    good: dict[int, float] = {}
    for entry, temp, rain, wind, is_day in zip(times, temps, rains, winds, is_days):
        if "T" not in entry:
            raise NeedsSetup("The forecast has an unreadable time.")
        try:
            moment = datetime.fromisoformat(entry)
        except ValueError:
            raise NeedsSetup("The forecast has an unreadable time.") from None
        moment = moment.replace(tzinfo=place_tz) if moment.tzinfo is None else moment.astimezone(place_tz)
        if moment.date() != place_today or moment.hour > 21:
            continue
        if moment + timedelta(hours=1) <= place_now:
            continue
        if (is_day == 1
                and rain <= settings["rain"]
                and wind <= settings["wind"]
                and settings["cold"] <= temp <= settings["warm"]):
            good[moment.hour] = float(temp)

    if not good:
        return None

    ranges: list[tuple[int, int]] = []
    for hour in sorted(good):
        if ranges and hour == ranges[-1][1] + 1:
            ranges[-1] = (ranges[-1][0], hour)
        else:
            ranges.append((hour, hour))

    items = []
    for start, end in ranges[:3]:
        span = [good[h] for h in range(start, end + 1)]
        low, high = _degrees(min(span)), _degrees(max(span))
        window = home.say(f"{start:02d}:00 to {end + 1:02d}:00", f"{start:02d}:00 bis {end + 1:02d}:00")
        note = f"{low}°" if low == high else home.say(f"{low}° to {high}°", f"{low}° bis {high}°")
        items.append(Item(window, note=note))

    summary = (
        home.say("Good window today · Open-Meteo", "Gutes Fenster heute · Open-Meteo")
        if len(items) == 1
        else home.say("Good windows today · Open-Meteo", "Gute Fenster heute · Open-Meteo")
    )
    return Card(title, text=summary, items=items, icon="sun")


def _is_number(value) -> bool:
    return not isinstance(value, bool) and isinstance(value, (int, float)) and math.isfinite(value)


def _degrees(value: float) -> str:
    return f"{round(value)}".replace("-", "−")
