"""Days until something. A good first plug-in to read."""
from datetime import date

from wandbild.kit import Card, day, plugin, text


@plugin("countdown", "Countdown", about="The days until something you look forward to", icon="hourglass", every="1h",
        settings=[text("what", "What", help="For example Summer holidays"), day("on", "Date")],
        sample={"card": Card("Summer holidays", "12", "days", icon="hourglass")})
def countdown(settings, home):
    left = (date.fromisoformat(settings["on"]) - home.today).days
    if left < 0:
        return None
    if left == 0:
        return Card(settings["what"], home.say("Today", "Heute"), icon="hourglass")
    unit = home.say("day", "Tag") if left == 1 else home.say("days", "Tage")
    return Card(settings["what"], str(left), unit, icon="hourglass")
