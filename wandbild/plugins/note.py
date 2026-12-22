"""A few words of your own on the wall."""
from wandbild.kit import Card, plugin, text


@plugin("note", "Note", about="A few words of your own", icon="note", every="1h",
        settings=[text("title", "Heading", required=False), text("words", "Text")],
        sample={"title": "Good morning", "words": "Swimming things are by the door."})
def note(settings, home):
    return Card(settings["title"], text=settings["words"], icon="note")
