"""Only the Home Assistant entities that currently need attention."""
import re

from wandbild.kit import Card, Item, NeedsSetup, NotThere, plugin, secret, text

ENTITY_ID = re.compile(r"[a-z_]+\.[a-z0-9_]+")
DEFAULT_STATES = frozenset({"on", "open", "unavailable", "unknown"})


def _parse_entities(raw: str) -> list[tuple[str, frozenset[str]]]:
    if not isinstance(raw, str) or not raw.strip():
        raise NeedsSetup("Enter at least one entity.")
    entries = [part.strip() for part in raw.split(";") if part.strip()]
    if not entries:
        raise NeedsSetup("Enter at least one entity.")
    parsed = []
    for entry in entries:
        if "=" in entry:
            entity_id, raw_states = entry.split("=", 1)
            states = frozenset(part.strip() for part in raw_states.split("|") if part.strip())
            if not states:
                raise NeedsSetup(f"Entity '{entity_id.strip()}' has no states after '='.")
        else:
            entity_id, states = entry, DEFAULT_STATES
        entity_id = entity_id.strip()
        if not ENTITY_ID.fullmatch(entity_id):
            raise NeedsSetup(f"Entity '{entity_id}' must look like sensor.living_room_temperature.")
        parsed.append((entity_id, states))
    return parsed


def _is_not_found(error: NotThere) -> bool:
    return re.search(r"\bHTTP 404\b", str(error)) is not None


@plugin("house_status", "House status", about="Only what needs attention at home", icon="house", every="1m",
        settings=[text("address", "Address", default="http://homeassistant.local:8123"),
                  secret("token", "Access token",
                         help="In Home Assistant: your profile, Security, Long-lived access tokens"),
                  text("entities", "Entities",
                       help="Separated by semicolons. Each is an entity_id, or entity_id=state|state to name the "
                            "states that need attention, for example binary_sensor.front_door=on; "
                            "sensor.freezer_temperature=unavailable|unknown")],
        sample={"card": Card("At home", value="2",
                             items=[Item("Garden gate", "open"), Item("Cellar window", "on")],
                             icon="house", facts={"house": "attention"})})
def house_status(settings, home):
    raw_address = settings.get("address")
    raw_token = settings.get("token")
    if not isinstance(raw_address, str) or not raw_address.strip():
        raise NeedsSetup("Enter the Home Assistant address.")
    if not isinstance(raw_token, str) or not raw_token.strip():
        raise NeedsSetup("Enter the Home Assistant access token.")
    entities = _parse_entities(settings.get("entities", ""))
    address = raw_address.strip().rstrip("/")
    headers = {"Authorization": f"Bearer {raw_token.strip()}"}
    items = []
    for entity_id, watch_states in entities:
        try:
            data = home.json(f"{address}/api/states/{entity_id}", headers)
        except NotThere as error:
            if not _is_not_found(error):
                raise
            items.append(Item(entity_id, "unavailable"))
            continue
        if not isinstance(data, dict):
            raise NeedsSetup(f"Home Assistant did not answer with an object for '{entity_id}'.")
        raw_state = data.get("state")
        state = "unknown" if raw_state is None else str(raw_state)
        about = data.get("attributes") if isinstance(data.get("attributes"), dict) else {}
        label = str(about.get("friendly_name") or entity_id)
        if state in watch_states:
            items.append(Item(label, state))
    if not items:
        return None
    return Card(home.say("At home", "Zuhause"), value=str(len(items)), items=items, icon="house",
                facts={"house": "attention"})
