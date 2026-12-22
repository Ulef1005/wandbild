"""What Wandbild says, in the words of Home Assistant. Nothing here needs Home Assistant, so Wandbild's own tests read it too."""
DOMAIN = "wandbild"

# the state of a display in Wandbild's answer -> the state of the sensor
STATUS = {
    "showing": "showing", "in_use": "in_use", "waking": "waking", "off_by_hand": "off", "resting": "resting",
    "going_to_sleep": "resting", "rest": "resting", "turned_on_by_hand": "left_alone", "chosen_by_hand": "left_alone",
    "left_alone": "left_alone", "no_answer": "no_answer", "does_not_wake": "problem", "sleep_failed": "problem",
    "failed": "problem", "render_failed": "problem",
}
PAUSED, NOT_CONNECTED = "paused", "not_connected"
STATUSES = [*dict.fromkeys(STATUS.values()), PAUSED, NOT_CONNECTED]
REASONS = ["by_hand", "special_day", "rule", "moment", "any", "no_plan", "no_pictures"]
WITH_CARDS = ("art_info", "info")


def status(display: dict) -> str | None:
    """None while Wandbild has not looked at the display yet."""
    if not display["enabled"]:
        return PAUSED
    if display["needs"]:
        return NOT_CONNECTED
    return STATUS.get((display["now"] or {}).get("state"))


def reason(display: dict) -> str | None:
    kind = ((display["now"] or {}).get("why") or {}).get("kind")
    return kind if kind in REASONS and status(display) in ("showing", "left_alone") else None


def picture(display: dict) -> dict | None:
    """The picture that hangs there now."""
    return display["picture"] if status(display) == "showing" else None


def hanging(display: dict, now: float) -> tuple:
    """Changes when the display shows something else. Cards change without a word, so they count as new every ten minutes."""
    shown = display["now"] or {}
    return (status(display) == "showing", shown.get("key"), shown.get("picture"), str(shown.get("pictures")), shown.get("show"),
            int(now // 600) if shown.get("show") in WITH_CARDS else 0)
