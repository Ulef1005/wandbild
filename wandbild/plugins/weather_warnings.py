"""Official weather warnings for a place in Austria. Warnings: GeoSphere Austria, CC BY 4.0."""
import urllib.parse
from datetime import datetime

from wandbild.kit import Card, Item, NeedsSetup, plugin, text

KINDS = {
    1: ("Storm", "Sturm"),
    2: ("Rain", "Regen"),
    3: ("Snow", "Schnee"),
    4: ("Black ice", "Glatteis"),
    5: ("Thunderstorm", "Gewitter"),
    6: ("Heat", "Hitze"),
    7: ("Cold", "Kälte"),
}
LEVELS = {
    1: ("Yellow", "Gelb"),
    2: ("Orange", "Orange"),
    3: ("Red", "Rot"),
}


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


def _parse_time(value) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        return datetime.strptime(value, "%d.%m.%Y %H:%M")
    except ValueError:
        return None


@plugin("weather_warnings", "Weather warnings",
        about="Official weather warnings for a place in Austria, from GeoSphere Austria", icon="storm", every="30m",
        settings=[text("place", "Town", help="For example Schwechat")],
        sample={"card": Card("Nordheim", "", items=[Item("Storm", "Fri 14:00", "Orange")], icon="storm")})
def weather_warnings(settings, home):
    place = _find_place(settings["place"], home)
    lang = "de" if home.language == "de" else "en"
    data = home.json("https://warnungen.zamg.at/wsapp/api/getWarningsForCoords?" + urllib.parse.urlencode(
        {"lat": place["latitude"], "lon": place["longitude"], "lang": lang}))
    if not isinstance(data, dict) or not isinstance(data.get("properties"), dict):
        raise NeedsSetup("The address did not answer with data that can be read.")
    raw = data["properties"].get("warnings")
    if not isinstance(raw, list):
        raise NeedsSetup("The address did not answer with data that can be read.")
    now = home.now
    active = []
    for entry in raw:
        props = entry.get("properties") if isinstance(entry, dict) else None
        if not isinstance(props, dict):
            continue
        begin, end = _parse_time(props.get("begin")), _parse_time(props.get("end"))
        if begin is None or end is None or end <= now or end <= begin:
            continue
        kind = home.say(*KINDS.get(props.get("warntypid"), ("Weather warning", "Wetterwarnung")))
        level_id = props.get("warnstufeid")
        level_text = home.say(*LEVELS[level_id]) if level_id in LEVELS else ""
        level_rank = level_id if isinstance(level_id, int) else 0
        when = f"{begin:%H:%M}" if begin.date() == home.today else f"{home.day_name(begin.date(), short=True)} {begin:%H:%M}"
        upcoming = begin > now
        if upcoming:
            when = home.say(f"from {when}", f"ab {when}")
        active.append((upcoming, -level_rank, begin, Item(kind, when, level_text)))
    if not active:
        return None
    active.sort(key=lambda entry: (entry[0], entry[1], entry[2]))
    return Card(settings["place"], items=[item for _, _, _, item in active], icon="storm")
