"""One value from Home Assistant: a sensor, a door, a battery."""
import re

from wandbild.kit import Card, NeedsSetup, plugin, secret, text


@plugin("home_assistant", "Home Assistant", about="A sensor or any other state from Home Assistant", icon="house", every="1m",
        settings=[text("address", "Address", default="http://homeassistant.local:8123"),
                  secret("token", "Access token", help="In Home Assistant: your profile, Security, Long-lived access tokens"),
                  text("entity", "Entity", help="For example sensor.living_room_temperature"),
                  text("title", "Heading", required=False)],
        sample={"card": Card("Living room", "21.5", "°C", icon="house")})
def home_assistant(settings, home):
    if not re.fullmatch(r"[a-z_]+\.[a-z0-9_]+", settings["entity"]):
        raise NeedsSetup("An entity looks like sensor.living_room_temperature.")
    data = home.json(f"{settings['address'].rstrip('/')}/api/states/{settings['entity']}",
                     {"Authorization": f"Bearer {settings['token']}"})
    if data.get("state") in (None, "unknown", "unavailable"):
        return None
    about = data.get("attributes") or {}
    return Card(settings["title"] or str(about.get("friendly_name") or settings["entity"]), str(data["state"]),
                str(about.get("unit_of_measurement") or ""), icon="house",
                facts={settings["entity"]: str(data["state"])})
