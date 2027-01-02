"""The weather from Open-Meteo: free, without an account."""
import urllib.parse

from wandbild.kit import Card, Item, NeedsSetup, choice, plugin, text

KINDS = {  # WMO weather codes -> (the fact a rule reacts to, English, German)
    0: ("sun", "Clear sky", "Klarer Himmel"), 1: ("sun", "Mostly sunny", "Meist sonnig"),
    2: ("clouds", "Partly cloudy", "Teils bewölkt"), 3: ("clouds", "Overcast", "Bedeckt"),
    45: ("fog", "Fog", "Nebel"), 48: ("fog", "Freezing fog", "Gefrierender Nebel"),
    **dict.fromkeys((51, 53, 55, 56, 57), ("rain", "Drizzle", "Nieselregen")),
    **dict.fromkeys((61, 63, 65, 66, 67), ("rain", "Rain", "Regen")),
    **dict.fromkeys((71, 73, 75, 77, 85, 86), ("snow", "Snow", "Schnee")),
    **dict.fromkeys((80, 81, 82), ("rain", "Showers", "Regenschauer")),
    **dict.fromkeys((95, 96, 99), ("storm", "Thunderstorm", "Gewitter")),
}


@plugin("weather", "Weather", about="Today and the next days, from Open-Meteo", icon="sun", every="30m",
        settings=[text("place", "Town", help="For example Vienna, or Salem, Oregon. Weather data by Open-Meteo.com"),
                  choice("unit", "Temperature", [("celsius", "Celsius"), ("fahrenheit", "Fahrenheit")])],
        sample={"card": Card("Vienna", "4", "°", "Snow", [Item("Snow", "Tomorrow", "−1° to 3°"),
                             Item("Overcast", "Thu", "0° to 5°")], "snow", {"weather": "snow"})})
def weather(settings, home):
    name, _, region = settings["place"].partition(",")
    found = home.json("https://geocoding-api.open-meteo.com/v1/search?" + urllib.parse.urlencode(
        {"name": name.strip(), "count": 10, "language": home.language})).get("results") or []
    region = region.strip().casefold()
    place = next((p for p in found if not region or region in f"{p.get('admin1')} {p.get('country')} "
                  f"{p.get('country_code')}".casefold()), None)
    if not place:
        raise NeedsSetup("This town was not found.")
    data = home.json("https://api.open-meteo.com/v1/forecast?" + urllib.parse.urlencode({
        "latitude": place["latitude"], "longitude": place["longitude"], "current": "temperature_2m,weather_code",
        "daily": "weather_code,temperature_2m_min,temperature_2m_max", "timezone": "auto", "forecast_days": 4,
        "temperature_unit": settings["unit"]}))
    fact, *words = KINDS.get(data["current"]["weather_code"], ("", "", ""))
    daily, items = data["daily"], []
    for n in range(1, 4):
        day = home.today.fromisoformat(daily["time"][n])
        low, high = (degrees(daily[f"temperature_2m_{key}"][n]) for key in ("min", "max"))
        _, *ahead = KINDS.get(daily["weather_code"][n], ("", "", ""))
        items.append(Item(home.say(*ahead), home.day_name(day, short=True), home.say(f"{low}° to {high}°", f"{low}° bis {high}°")))
    return Card(place["name"], degrees(data["current"]["temperature_2m"]), "°", home.say(*words), items, fact,
                {"weather": fact})


def degrees(value) -> str:
    return f"{round(value)}".replace("-", "−")
