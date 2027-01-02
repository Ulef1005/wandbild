"""A tip for today's clothes, from Open-Meteo: free, without an account."""
import urllib.parse

from wandbild.kit import Card, Item, NeedsSetup, number, plugin, text


def _find_place(query: str, home) -> dict:
    name, _, region = query.partition(",")
    data = home.json("https://geocoding-api.open-meteo.com/v1/search?" + urllib.parse.urlencode(
        {"name": name.strip(), "count": 10, "language": home.language}))
    if not isinstance(data, dict) or not isinstance(data.get("results"), list):
        raise NeedsSetup("The address did not answer with data that can be read.")
    region = region.strip().casefold()
    place = next((p for p in data["results"] if isinstance(p, dict)
                  and p.get("latitude") is not None and p.get("longitude") is not None
                  and (not region or region in f"{p.get('admin1')} {p.get('country')} "
                       f"{p.get('country_code')}".casefold())), None)
    if not place:
        raise NeedsSetup("This town was not found.")
    return place


@plugin("what_to_wear", "What to wear", about="A tip for today's clothes, from the forecast at Open-Meteo",
        icon="sun", every="3h",
        settings=[text("place", "Town", help="For example Vienna. Weather data by Open-Meteo.com"),
                  number("cold", "Cold below (°)", default=5, low=-30, high=20),
                  number("warm", "Warm from (°)", default=20, low=5, high=40),
                  number("rain", "Rain from (percent)", default=40, low=0, high=100)],
        sample={"card": Card("Nordheim", items=[Item("Warm jacket"), Item("Rain boots")], icon="rain")})
def what_to_wear(settings, home):
    if settings["cold"] >= settings["warm"]:
        raise NeedsSetup("Cold must be below warm.")
    place = _find_place(settings["place"], home)
    data = home.json("https://api.open-meteo.com/v1/forecast?" + urllib.parse.urlencode({
        "latitude": place["latitude"],
        "longitude": place["longitude"],
        "daily": "temperature_2m_min,temperature_2m_max,precipitation_probability_max,weather_code",
        "timezone": "auto",
        "forecast_days": 1,
    }))
    bad = NeedsSetup("The forecast did not answer with data that can be read.")
    daily = data.get("daily") if isinstance(data, dict) else None
    if not isinstance(daily, dict):
        raise bad
    keys = ("temperature_2m_min", "temperature_2m_max", "precipitation_probability_max", "weather_code")
    if any(not isinstance(daily.get(key), list) or not daily[key] for key in keys):
        raise bad
    low = daily["temperature_2m_min"][0]
    high = daily["temperature_2m_max"][0]
    if any(isinstance(value, bool) or not isinstance(value, (int, float)) for value in (low, high)):
        raise bad
    rain_chance = daily["precipitation_probability_max"][0]
    code = daily["weather_code"][0]
    tips = []
    if low < settings["cold"]:
        tips.append(Item(home.say("Warm jacket", "Warme Jacke")))
    elif low < settings["cold"] + 6:
        tips.append(Item(home.say("Light jacket", "Leichte Jacke")))
    rain_applies = rain_chance is not None and rain_chance >= settings["rain"]
    if rain_applies:
        tips.append(Item(home.say("Rain boots", "Gummistiefel")))
    sun_applies = high >= settings["warm"] and code in (0, 1)
    if sun_applies:
        tips.append(Item(home.say("Sun cap", "Sonnenkappe")))
    if not tips:
        tips.append(Item(home.say("Light clothes", "Leichte Kleidung")))
    icon = "rain" if rain_applies else ("sun" if sun_applies else "clouds")
    return Card(settings["place"], items=tips, icon=icon)
