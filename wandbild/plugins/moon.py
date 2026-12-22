"""The phase of the moon, worked out without a network."""
from datetime import UTC, datetime

from wandbild.kit import Card, plugin

MONTH = 29.530588853
NAMES = [("New moon", "Neumond"), ("Waxing crescent", "Zunehmende Sichel"), ("First quarter", "Erstes Viertel"),
         ("Waxing moon", "Zunehmender Mond"), ("Full moon", "Vollmond"), ("Waning moon", "Abnehmender Mond"),
         ("Last quarter", "Letztes Viertel"), ("Waning crescent", "Abnehmende Sichel")]


@plugin("moon", "Moon", about="The phase of the moon", icon="moon", every="1h", sample={})
def moon(settings, home):
    age = (home.now.astimezone(UTC) - datetime(2000, 1, 6, 18, 14, tzinfo=UTC)).total_seconds() / 86400 % MONTH
    phase = round(age / MONTH * 8) % 8
    until = round((MONTH / 2 - age) % MONTH)
    note = "" if phase == 4 else home.say(f"Full moon in {until} days", f"Vollmond in {until} Tagen")
    return Card(home.say(*NAMES[phase]), text=note, icon="moon", facts={"moon": "full" if phase == 4 else ""})
