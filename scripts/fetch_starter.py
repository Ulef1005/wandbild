"""Fetch the starter collection from the Cleveland Museum of Art's Open Access API into wandbild/starter/.

    python scripts/fetch_starter.py

Each work is taken only when the museum's own record says CC0. That covers the United States; in Europe a work can stay
protected for 70 years after its artist's death, so an artist who died in the last 70 years is refused, too, and one
whose year of death the museum does not name. The pictures are scaled to 2400 px on the long side.
`collection.json` beside them keeps the title, artist, date, museum, link and licence of each one, and its tags.
Nothing is written unless every work passes.
"""
import io
import json
import os
import shutil
import sys
import tempfile
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

from PIL import Image

OUT = Path(__file__).resolve().parents[1] / "wandbild" / "starter"
API = "https://openaccess-api.clevelandart.org/api/artworks/"
AGENT = {"User-Agent": "wandbild-starter/1.0"}
LONG_SIDE = 2400

# Cleveland id -> the tags that rules and moments use
WORKS = {
    141639: "evening sunset forest summer", 137224: "city sun", 143602: "forest water", 95270: "evening sunset",
    122351: "night city", 138359: "still-life", 167560: "evening sunset autumn", 141168: "mountains clouds",
    134072: "autumn forest", 169767: "autumn water", 152495: "winter snow night", 141995: "winter snow people city",
    95272: "spring garden sun", 173480: "spring flowers", 143278: "modern abstract", 164630: "modern still-life",
    142792: "modern people", 142659: "sea summer", 135185: "mountains summer", 125249: "autumn city people",
    84371: "clouds sunset sea", 126086: "rain", 106088: "storm sea", 92480: "clouds sea summer",
    111654: "sun mountains summer", 118800: "storm mountains", 162089: "summer sea sun people",
    121356: "christmas people winter", 130982: "christmas", 150968: "storm forest night",
}

# Cleveland id -> how much of the photo to cut away (left, top, right, bottom, in percent): the canvas edge, not the painting
EDGES = {152495: (4, 6, 4, 6), 141995: (5, 13, 5, 17), 164630: (1, 1, 1, 1), 143278: (4, 3.5, 4.6, 6.4), 138359: (2, 2, 2, 2), 141639: (.6, .6, .6, .6)}


def get(url: str) -> bytes:
    with urllib.request.urlopen(urllib.request.Request(url, headers=AGENT), timeout=60) as answer:
        return answer.read()


def protected(makers: list[dict]) -> str | None:
    """Why the work may still be protected in Europe, or None when each artist is known to be dead for 70 years."""
    if not makers or not all(maker.get("description") for maker in makers):
        return "no artist is named"
    for maker in makers:
        died = str(maker.get("death_year") or "")
        if not died.isdigit() or not 1000 < int(died) < date.today().year - 70:
            return f"{maker['description']}, died {died or 'in an unknown year'}"
    return None


def fetch(number: int, tags: str) -> tuple[dict, bytes] | str:
    """The work's entry and its picture, or the reason it was refused."""
    record = json.loads(get(f"{API}{number}"))["data"]
    if record.get("share_license_status") != "CC0":
        return f"{number}: licence is {record.get('share_license_status')!r}"
    makers = record.get("creators") or []
    if reason := protected(makers):
        return f"{number}: may still be protected in Europe: {reason}"
    picture = Image.open(io.BytesIO(get(record["images"]["print"]["url"]))).convert("RGB")
    left, top, right, bottom = EDGES.get(number, (0, 0, 0, 0))
    wide, high = picture.size
    picture = picture.crop((round(wide * left / 100), round(high * top / 100),
                            round(wide * (1 - right / 100)), round(high * (1 - bottom / 100))))
    picture.thumbnail((LONG_SIDE, LONG_SIDE), Image.Resampling.LANCZOS)
    name = f"cma-{number}.jpg"
    data = io.BytesIO()
    picture.save(data, "JPEG", quality=82, optimize=True, progressive=True)
    return {"id": f"cma-{number}", "file": name, "title": " ".join(record["title"].split()).split(" (number ")[0],
            "artist": makers[0]["description"].split(" (")[0],
            "date": record.get("creation_date") or "", "museum": "The Cleveland Museum of Art",
            "url": record["url"], "licence": "CC0 1.0", "tags": tags.split(),
            "width": picture.width, "height": picture.height}, data.getvalue()


def main() -> int:
    with ThreadPoolExecutor(max_workers=6) as pool:  # a few at a time: polite to the museum's server
        results = list(pool.map(fetch, WORKS.keys(), WORKS.values()))
    refused = [entry for entry in results if isinstance(entry, str)]
    for line in refused:
        print("refused", line, file=sys.stderr)
    if refused:
        return 1
    OUT.parent.mkdir(parents=True, exist_ok=True)
    collection = [entry for entry, _ in results]
    stage = Path(tempfile.mkdtemp(dir=OUT.parent, prefix=".starter-"))
    backup = OUT.parent / (OUT.name + ".old")
    swapped = False
    try:
        if backup.exists():
            if OUT.exists():
                shutil.rmtree(backup)
            else:
                backup.rename(OUT)
        if OUT.exists():
            for kept in OUT.iterdir():
                if kept.name != "collection.json" and not (kept.name.startswith("cma-") and kept.suffix == ".jpg"):
                    shutil.copy2(kept, stage / kept.name) if kept.is_file() else shutil.copytree(kept, stage / kept.name)
        for entry, data in results:
            (stage / entry["file"]).write_bytes(data)
        (stage / "collection.json").write_text(json.dumps(collection, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        os.chmod(stage, OUT.stat().st_mode & 0o777 if OUT.exists() else 0o755)
        if OUT.exists():
            OUT.rename(backup)
        try:
            stage.rename(OUT)
        except BaseException:
            if backup.exists() and not OUT.exists():
                backup.rename(OUT)
            raise
        swapped = True
    finally:
        if stage.exists():
            shutil.rmtree(stage)
        if swapped and backup.exists():
            shutil.rmtree(backup)
    print(f"{len(collection)} works saved")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
