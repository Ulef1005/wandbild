"""Football results from OpenLigaDB: free, without a key, attributed under ODbL."""
import re
import urllib.parse
from datetime import datetime, timezone

from wandbild.kit import Card, Item, NeedsSetup, plugin, text

_LEAGUE = re.compile(r"[a-z0-9]+")
_BAD_ANSWER = "The results did not come in the expected form."


@plugin(
    "football_results",
    "Football",
    about="The last result and the next match of your club, from OpenLigaDB (ODbL)",
    icon="puzzle",
    every="10m",
    settings=[
        text("league", "League", default="bl1", help="OpenLigaDB league code, for example bl1 (1. Bundesliga)"),
        text("club", "Club", help="The name as OpenLigaDB writes it, for example FC Bayern München"),
    ],
    sample={
        "card": Card(
            "Example United",
            "2:1",
            text="Last result: Sample FC",
            items=[Item("City Rovers", "Saturday 15:30", "next")],
            icon="puzzle",
        )
    },
)
def football_results(settings, home):
    league = settings["league"]
    if not _LEAGUE.fullmatch(league):
        raise NeedsSetup("The league code may use only lowercase letters and digits.")
    club = settings["club"]
    club_key = club.casefold()
    season = home.now.year if home.now.month >= 7 else home.now.year - 1

    matches = _load_club_matches(home, league, season, club_key)
    if not any(finished for _, finished, _, _ in matches):
        matches = matches + _load_club_matches(home, league, season - 1, club_key)
    if not matches:
        raise NeedsSetup("This club was not found in this league.")

    now = home.now.astimezone()
    running = [m for m in matches if not m[1] and m[0] is not None and m[0] <= now]
    finished = [m for m in matches if m[1] and m[0] is not None and m[3] is not None]
    upcoming = [m for m in matches if not m[1] and m[0] is not None and m[0] > now]

    if running:
        _, _, _, score = max(running, key=lambda m: m[0])
        return Card(club, score or "", text=home.say("Now playing", "Läuft gerade"), icon="puzzle")

    if not finished and not upcoming:
        return None

    value, line = "", ""
    if finished:
        _, _, opponent, value = max(finished, key=lambda m: m[0])
        line = f"{home.say('Last result', 'Letztes Ergebnis')}: {opponent}"

    items = []
    if upcoming:
        kickoff, _, opponent, _ = min(upcoming, key=lambda m: m[0])
        when = f"{home.day_name(kickoff.date())} {kickoff.strftime('%H:%M')}"
        items.append(Item(opponent, when=when, note=home.say("next", "nächstes")))

    return Card(club, value, text=line, items=items, icon="puzzle")


def _load_club_matches(home, league: str, season: int, club_key: str) -> list[tuple]:
    quoted = urllib.parse.quote(league, safe="")
    data = home.json(f"https://api.openligadb.de/getmatchdata/{quoted}/{season}")
    if not isinstance(data, list):
        raise NeedsSetup(_BAD_ANSWER)
    found = []
    try:
        for match in data:
            if not isinstance(match, dict):
                raise TypeError("match must be an object")
            team1, team2 = match["team1"], match["team2"]
            if not isinstance(team1, dict) or not isinstance(team2, dict):
                raise TypeError("team must be an object")
            finished = match["matchIsFinished"]
            if not isinstance(finished, bool):
                raise TypeError("matchIsFinished must be a bool")
            name1, name2 = _team_names(team1), _team_names(team2)
            score = _score(match["matchResults"])
            kickoff = _kickoff(match)
            if club_key in name1:
                found.append((kickoff, finished, team2["teamName"], score))
            elif club_key in name2:
                found.append((kickoff, finished, team1["teamName"], score))
    except (KeyError, TypeError, ValueError, IndexError):
        raise NeedsSetup(_BAD_ANSWER) from None
    return found


def _team_names(team: dict) -> set[str]:
    name = team["teamName"]
    if not isinstance(name, str):
        raise TypeError("teamName must be a string")
    names = {name.casefold()}
    short = team.get("shortName")
    if isinstance(short, str) and short:
        names.add(short.casefold())
    return names


def _whole(value) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError("expected an integer")
    return value


def _score(results) -> str | None:
    if not isinstance(results, list):
        raise TypeError("matchResults must be a list")
    if not results:
        return None
    for entry in results:
        if not isinstance(entry, dict):
            raise TypeError("result must be an object")
        _whole(entry["resultOrderID"])
        _whole(entry["pointsTeam1"])
        _whole(entry["pointsTeam2"])
    best = max(results, key=lambda entry: entry["resultOrderID"])
    return f"{best['pointsTeam1']}:{best['pointsTeam2']}"


def _kickoff(match: dict) -> datetime:
    raw_utc = match.get("matchDateTimeUTC")
    if raw_utc:
        if not isinstance(raw_utc, str):
            raise TypeError("matchDateTimeUTC must be a string")
        parsed = datetime.fromisoformat(raw_utc.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone()
    raw_local = match.get("matchDateTime")
    if raw_local:
        if not isinstance(raw_local, str):
            raise TypeError("matchDateTime must be a string")
        from zoneinfo import ZoneInfo

        parsed = datetime.fromisoformat(raw_local)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=ZoneInfo("Europe/Berlin"))
        return parsed.astimezone()
    raise ValueError("missing kickoff time")
