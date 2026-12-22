"""Custom rules: in these moments, only or never hang pictures with these tags."""
from wandbild.kit import choice, rule, tags

SHOWS = [("any", "Any art"), ("art", "Art alone"), ("art_info", "Art and information"),
         ("collage", "A collage")]
DAYS = [("any", "Every day"), ("weekday", "Weekdays"), ("free", "Free days")]


def sentence(settings):
    where = {"any": "Whenever art hangs", "art": "When art hangs alone",
             "art_info": "When art hangs with information", "collage": "In a collage"}[settings["show"]]
    days = {"any": "", "weekday": " on weekdays", "free": " on free days"}[settings["day"]]
    names = [f"“{tag.replace('-', ' ').capitalize()}”" for tag in settings["tags"]]
    return f"{where}{days}, {settings['use']} use pictures tagged {' or '.join(names)}"


@rule("custom", "Custom rule", about="Only or never hang certain pictures", describe=sentence, settings=[
    choice("show", "When the display shows", SHOWS),
    choice("day", "On", DAYS),
    choice("use", "Use", [("only", "Only these pictures"), ("never", "Never these pictures")]),
    tags("tags", "Pictures tagged", help="One of the tags is enough. Wide is landscape, upright is portrait.")])
def custom(settings, moment, pictures):
    if settings["show"] not in ("any", moment["show"]) or settings["day"] not in ("any", moment["day"]):
        return pictures
    named = set(settings["tags"])
    if settings["use"] == "only":  # what a picture is about, not what is far behind it
        return [picture for picture in pictures if named & set(picture["tags"]) - set(picture["side"])]
    return [picture for picture in pictures if not named & set(picture["tags"])]
