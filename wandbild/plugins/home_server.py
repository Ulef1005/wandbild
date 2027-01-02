"""The state of a home server from its own Uptime Kuma public status page."""
import urllib.parse

from wandbild.kit import Card, Item, NeedsSetup, plugin, secret, text

_BAD_ADDRESS = "The address must be the status page, starting with http:// or https://."
_BAD_ANSWER = "The status page did not come in the expected form."
_STATUS_WORDS = {
    0: ("Down", "Ausfall"),
    2: ("Pending", "Prüfung"),
    3: ("Maintenance", "Wartung"),
}


@plugin(
    "home_server",
    "Home server",
    about="The state of the home server from its Uptime Kuma status page",
    icon="house",
    every="5m",
    settings=[
        secret(
            "address",
            "Status page address",
            help="The public status page of your Uptime Kuma server, as in the browser. For example https://kuma.example.org/status/home",
        ),
        text("title", "Heading", default="Home server", required=False),
    ],
    sample={"card": Card("Home server", "All fine", icon="house", facts={"server": "fine"})},
)
def home_server(settings, home):
    base, slug = _split_address(settings["address"])
    quoted = urllib.parse.quote(slug, safe="")
    page = home.json(f"{base}/api/status-page/{quoted}")
    heartbeats = home.json(f"{base}/api/status-page/heartbeat/{quoted}")
    monitors, statuses = _parse(page, heartbeats)
    if not monitors:
        raise NeedsSetup("The status page lists no monitors.")

    down = []
    for monitor_id, name in monitors:
        status = statuses.get(monitor_id, 0)
        if status != 1:
            words = _STATUS_WORDS.get(status, _STATUS_WORDS[0])
            down.append(Item(name, when=home.say(*words)))

    title = settings["title"] or "Home server"
    if not down:
        return Card(title, value=home.say("All fine", "Alles gut"), icon="house", facts={"server": "fine"})
    return Card(
        title,
        value=str(len(down)),
        unit=home.say("not up", "nicht ok"),
        items=down,
        icon="house",
        facts={"server": "down"},
    )


def _split_address(raw: str) -> tuple[str, str]:
    try:
        parsed = urllib.parse.urlsplit(raw)
    except ValueError:
        raise NeedsSetup(_BAD_ADDRESS) from None
    if parsed.scheme not in ("http", "https") or not parsed.netloc or "/status/" not in parsed.path:
        raise NeedsSetup(_BAD_ADDRESS)
    _, _, rest = parsed.path.partition("/status/")
    slug = rest.strip("/").split("/", 1)[0]
    if not slug:
        raise NeedsSetup(_BAD_ADDRESS)
    base = urllib.parse.urlunsplit((parsed.scheme, parsed.netloc, "", "", ""))
    return base, slug


def _parse(page, heartbeats) -> tuple[list[tuple[str, str]], dict[str, int]]:
    try:
        if not isinstance(page, dict):
            raise TypeError("page must be an object")
        groups = page["publicGroupList"]
        if not isinstance(groups, list):
            raise TypeError("publicGroupList must be a list")
        monitors = []
        for group in groups:
            if not isinstance(group, dict):
                raise TypeError("group must be an object")
            items = group["monitorList"]
            if not isinstance(items, list):
                raise TypeError("monitorList must be a list")
            for monitor in items:
                if not isinstance(monitor, dict):
                    raise TypeError("monitor must be an object")
                monitor_id = monitor["id"]
                if isinstance(monitor_id, bool) or not isinstance(monitor_id, (int, str)):
                    raise TypeError("monitor id must be int or str")
                name = monitor["name"]
                if not isinstance(name, str):
                    raise TypeError("monitor name must be str")
                monitors.append((str(monitor_id), name))

        if not isinstance(heartbeats, dict):
            raise TypeError("heartbeat payload must be an object")
        beats_by_id = heartbeats["heartbeatList"]
        if not isinstance(beats_by_id, dict):
            raise TypeError("heartbeatList must be an object")
        statuses: dict[str, int] = {}
        for monitor_id, _ in monitors:
            beats = beats_by_id.get(monitor_id)
            if beats is None or beats == []:
                continue
            if not isinstance(beats, list):
                raise TypeError("heartbeats must be a list")
            last = beats[-1]
            if not isinstance(last, dict):
                raise TypeError("heartbeat must be an object")
            status = last["status"]
            if isinstance(status, bool) or not isinstance(status, int):
                raise TypeError("status must be an int")
            statuses[monitor_id] = status
    except (KeyError, TypeError, ValueError, IndexError):
        raise NeedsSetup(_BAD_ANSWER) from None
    return monitors, statuses
