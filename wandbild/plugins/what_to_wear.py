"""A tip for today's clothes, from Open-Meteo: free, without an account."""
import urllib.parse

from wandbild.kit import Card, Item, NeedsSetup, number, plugin, text


def _find_place(query: str, home) -> dict:
    name, _, region = query.partition(",")
    found = home.json("https://geocoding-api.open-meteo.com/v1/search?" + urllib.parse.urlencode(
        {"name": name.strip(), "count": 10, "language": home.language})).get("results") or []
    region = region.strip().casefold()
    place = next((p for p in found if not region or region in f"{p.get('admin1')} {p.get('country')} "
                  f"{p.get('country_code')}".casefold()), None)
    if not place:
        raise NeedsSetup("This town was not found.")
    return place


@plugin("what_to_wear", "What to wear", about="A tip for today's clothes, from the forecast at Open-Meteo",
        icon="sun", every="3h",
        settings=[text("place", "Town", help="For example Vienna"),
                  number("cold", "Cold below (°)", default=5, low=-30, high=20),
                  number("warm", "Warm from (°)", default=20, low=5, high=40),
                  number("rain", "Rain from (percent)", default=40, low=0, high=100)],
        sample={"card": Card("Nordheim", items=[Item("Warm jacket"), Item("Rain boots")], icon="rain")})
def what_to_wear(settings, home):
    place = _find_place(settings["place"], home)
    data = home.json("https://api.open-meteo.com/v1/forecast?" + urllib.parse.urlencode({
        "latitude": place["latitude"],
        "longitude": place["longitude"],
        "daily": "temperature_2m_min,temperature_2m_max,precipitation_probability_max,weather_code",
        "timezone": "auto",
        "forecast_days": 1,
    }))
    daily = data["daily"]
    low = daily["temperature_2m_min"][0]
    high = daily["temperature_2m_max"][0]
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
