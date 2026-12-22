"""A value from any address that answers with JSON, without writing a plug-in."""
from wandbild.kit import Card, NeedsSetup, plugin, secret, text


@plugin("web_data", "Web data", about="A value from any address that answers with JSON", icon="link", every="15m",
        settings=[text("title", "Heading"), secret("address", "Address", help="Kept secret, as it may hold a key"),
                  text("path", "Where the value is", help="For example current.power, or items.0.name"),
                  text("unit", "Unit", required=False)],
        sample={"card": Card("Solar power", "3.2", "kW", icon="link")})
def web_data(settings, home):
    value = home.json(settings["address"])
    for step in settings["path"].split("."):
        try:
            value = value[int(step)] if isinstance(value, list) else value[step]
        except (KeyError, IndexError, ValueError, TypeError):
            raise NeedsSetup(f"The answer has nothing at “{step}”.") from None
    if isinstance(value, (dict, list)) or value is None:
        raise NeedsSetup("There is more than one value there. Go one step further.")
    return Card(settings["title"], str(value)[:60], settings["unit"], icon="link")
