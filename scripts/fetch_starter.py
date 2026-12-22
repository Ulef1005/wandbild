"""Fetch the starter collection from the Cleveland Museum of Art's Open Access API into wandbild/starter/.

    python scripts/fetch_starter.py

Each work is taken only when the museum's own record says CC0. The pictures are scaled to 2400 px on the long side.
`collection.json` beside them keeps the title, artist, date, museum, link and licence of each one, and its tags.
"""
import io
import json
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor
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
    134072: "autumn forest", 169767: "autumn water", 93015: "winter snow city", 131996: "winter snow",
    95272: "spring garden sun", 173480: "spring flowers", 143278: "modern abstract", 149112: "modern city",
    142792: "modern people", 130307: "modern sea", 135185: "mountains summer", 125249: "autumn city people",
    84371: "clouds sunset sea", 126086: "rain", 106088: "storm sea", 92480: "clouds sea summer",
    111654: "sun mountains summer", 118800: "storm mountains", 162089: "summer sea sun people",
    121356: "christmas people winter", 130982: "christmas", 150968: "storm forest night",
}

# Cleveland id -> how much of the photo to cut away (left, top, right, bottom, in percent): the canvas edge, not the painting
EDGES = {93015: (1, 2, 1, 2), 143278: (4, 3.5, 4.6, 6.4), 138359: (2, 2, 2, 2), 141639: (.6, .6, .6, .6)}


def get(url: str) -> bytes:
    with urllib.request.urlopen(urllib.request.Request(url, headers=AGENT), timeout=60) as answer:
        return answer.read()


def fetch(number: int, tags: str) -> dict | str:
    """The work's entry with its picture saved, or the reason it was refused."""
    record = json.loads(get(f"{API}{number}"))["data"]
    if record.get("share_license_status") != "CC0":
        return f"{number}: licence is {record.get('share_license_status')!r}"
    picture = Image.open(io.BytesIO(get(record["images"]["print"]["url"]))).convert("RGB")
    left, top, right, bottom = EDGES.get(number, (0, 0, 0, 0))
    wide, high = picture.size
    picture = picture.crop((round(wide * left / 100), round(high * top / 100),
                            round(wide * (1 - right / 100)), round(high * (1 - bottom / 100))))
    picture.thumbnail((LONG_SIDE, LONG_SIDE), Image.Resampling.LANCZOS)
    name = f"cma-{number}.jpg"
    picture.save(OUT / name, quality=82, optimize=True, progressive=True)
    makers = record.get("creators") or []
    return {"id": f"cma-{number}", "file": name, "title": " ".join(record["title"].split()),
            "artist": makers[0]["description"].split(" (")[0] if makers else "",
            "date": record.get("creation_date") or "", "museum": "The Cleveland Museum of Art",
            "url": record["url"], "licence": "CC0 1.0", "tags": tags.split(),
            "width": picture.width, "height": picture.height}


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(max_workers=6) as pool:  # a few at a time: polite to the museum's server
        results = list(pool.map(fetch, WORKS.keys(), WORKS.values()))
    collection = [entry for entry in results if isinstance(entry, dict)]
    refused = [entry for entry in results if isinstance(entry, str)]
    (OUT / "collection.json").write_text(json.dumps(collection, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{len(collection)} works saved")
    for line in refused:
        print("refused", line, file=sys.stderr)
    return 1 if refused else 0


if __name__ == "__main__":
    raise SystemExit(main())
