"""Museums around the world, through Wikidata and Wikimedia Commons: one search for all of them, without a key.

Wikidata knows which painting hangs where; Commons has the picture and its licence. A work is offered only when the
record of its file says public domain or CC0, and when its artist died more than 70 years ago, as Europe asks.
Both services want one question at a time from a program, so nothing here runs in parallel.
"""
import re
import urllib.parse

from wandbild import kit
from wandbild.kit import Museum, Work, art_source

WIKIDATA, COMMONS = "https://www.wikidata.org/w/api.php", "https://commons.wikimedia.org/w/api.php"
SMALLEST = 1600  # pixels on the long side; less looks soft on a 4K screen
WIDE = 3840  # Commons scales larger pictures to this width; the largest have more than 40,000 pixels
MUSEUMS = [Museum(*row) for row in [
    ("Q303139", "Belvedere, Vienna", "Austria"),
    ("Q95569", "Kunsthistorisches Museum, Vienna", "Austria"),
    ("Q1471477", "Royal Museum of Fine Arts, Antwerp", "Belgium"),
    ("Q377500", "Royal Museums of Fine Arts, Brussels", "Belgium"),
    ("Q671384", "National Gallery of Denmark, Copenhagen", "Denmark"),
    ("Q2983474", "Finnish National Gallery, Helsinki", "Finland"),
    ("Q3044768", "Louvre, Paris", "France"),
    ("Q23402", "Musée d\'Orsay, Paris", "France"),
    ("Q162111", "Alte Nationalgalerie, Berlin", "Germany"),
    ("Q165631", "Gemäldegalerie, Berlin", "Germany"),
    ("Q169542", "Hamburger Kunsthalle", "Germany"),
    ("Q812285", "Bavarian State Painting Collections, Munich", "Germany"),
    ("Q163804", "Städel, Frankfurt", "Germany"),
    ("Q252071", "Hungarian National Gallery, Budapest", "Hungary"),
    ("Q51252", "Uffizi, Florence", "Italy"),
    ("Q221092", "Mauritshuis, The Hague", "Netherlands"),
    ("Q190804", "Rijksmuseum, Amsterdam", "Netherlands"),
    ("Q224124", "Van Gogh Museum, Amsterdam", "Netherlands"),
    ("Q1132918", "National Museum, Oslo", "Norway"),
    ("Q153306", "National Museum, Warsaw", "Poland"),
    ("Q160112", "Prado, Madrid", "Spain"),
    ("Q176251", "Thyssen-Bornemisza, Madrid", "Spain"),
    ("Q842858", "Nationalmuseum, Stockholm", "Sweden"),
    ("Q194626", "Kunstmuseum Basel", "Switzerland"),
    ("Q685038", "Kunsthaus Zürich", "Switzerland"),
    ("Q2051997", "National Galleries of Scotland, Edinburgh", "United Kingdom"),
    ("Q180788", "National Gallery, London", "United Kingdom"),
    ("Q214867", "National Gallery of Art, Washington", "United States"),
    ("Q49133", "Museum of Fine Arts, Boston", "United States"),
    ("Q1744024", "Slovak National Gallery, Bratislava", "Slovakia"),
    ("Q6352575", "Yale Center for British Art, New Haven", "United States"),
    ("Q132783", "Hermitage, Saint Petersburg", "Russia"),
    ("Q195311", "National Museum, Kraków", "Poland"),
    ("Q2365880", "Museum of Fine Arts, Ghent", "Belgium"),
    ("Q1700481", "Minneapolis Institute of Art", "United States"),
    ("Q239303", "Art Institute of Chicago", "United States"),
    ("Q640447", "Musée Carnavalet, Paris", "France"),
    ("Q679527", "Museum Boijmans Van Beuningen, Rotterdam", "Netherlands"),
    ("Q1568434", "Yale University Art Gallery, New Haven", "United States"),
    ("Q1192305", "Smithsonian American Art Museum, Washington", "United States"),
    ("Q1201549", "Detroit Institute of Arts", "United States"),
    ("Q1565911", "Museum of Fine Arts, Houston", "United States"),
    ("Q1117704", "Indianapolis Museum of Art", "United States"),
    ("Q1641836", "Los Angeles County Museum of Art", "United States"),
    ("Q3783572", "Harvard Art Museums, Cambridge", "United States"),
    ("Q510324", "Philadelphia Museum of Art", "United States"),
    ("Q861252", "Museu Nacional d'Art de Catalunya, Barcelona", "Spain"),
    ("Q210081", "Walters Art Museum, Baltimore", "United States"),
    ("Q1419555", "National Gallery, Prague", "Czech Republic"),
    ("Q731126", "J. Paul Getty Museum, Los Angeles", "United States"),
    ("Q808462", "Barnes Foundation, Philadelphia", "United States"),
    ("Q1760539", "Saint Louis Art Museum", "United States"),
    ("Q2018379", "National Gallery of Ireland, Dublin", "Ireland"),
    ("Q430682", "Tate, London", "United Kingdom")]]


@art_source("museums", "Museums around the world", about="Paintings from museums on Wikimedia, free to use", museums=MUSEUMS)
def museums(words, home):
    asked = " ".join(re.findall(r"\w[\w'’-]*", words))  # without the signs that mean something to the search
    names = {museum.id: museum.name for museum in MUSEUMS if museum.id in home.museums}
    if not asked or not names:
        return []
    found = ask(home, WIKIDATA, action="query", list="search", srlimit=24, sroffset=24 * home.page,
                srsearch=f"{asked} haswbstatement:P31=Q3305213 haswbstatement:P18 haswbstatement:" +
                         "|".join(f"P195={number}" for number in names))
    home.more = "continue" in found
    works = entities(home, [hit["title"] for hit in found["query"]["search"]])
    makers = entities(home, list(dict.fromkeys(maker for work in works.values() for maker in values(work, "P170"))))
    free = {number: work for number, work in works.items() if values(work, "P18") and old(work, makers, home.today.year)}
    files = pictures(home, [values(work, "P18")[0] for work in free.values()])
    out = []
    for number, work in free.items():
        file = files.get(values(work, "P18")[0])
        museum = next((names[place] for place in values(work, "P195") if place in names), None)
        if file and museum:
            small, large, page, licence, size = file
            out.append(Work(number, label(work) or "Untitled", ", ".join(filter(None, (label(makers.get(maker)) for maker in values(work, "P170")))),
                            when(work), small, large, page, licence, museum, pixels=size))
    return out


def ask(home, service: str, **words) -> dict:
    url = service + "?" + urllib.parse.urlencode(words | {"format": "json"})
    if service == COMMONS:
        with kit.COMMONS_LOCK:
            return home.json(url)
    return home.json(url)


def entities(home, numbers: list[str]) -> dict:
    numbers = numbers[:50]  # as many as one question may name
    return ask(home, WIKIDATA, action="wbgetentities", ids="|".join(numbers), props="claims|labels")["entities"] if numbers else {}


def values(entity: dict, name: str) -> list:
    """What the record says, the preferred statements only when there are any."""
    claims = [claim for claim in entity.get("claims", {}).get(name, ())
              if claim["rank"] != "deprecated" and claim["mainsnak"]["snaktype"] == "value"]
    claims = [claim for claim in claims if claim["rank"] == "preferred"] or claims
    found = [claim["mainsnak"]["datavalue"]["value"] for claim in claims]
    return [value["id"] if isinstance(value, dict) and "id" in value else value for value in found]


def label(entity: dict | None) -> str:
    labels = (entity or {}).get("labels", {})
    best = next((labels[language] for language in ("en", "mul", "de", "fr", "nl") if language in labels), None)
    return (best or next(iter(labels.values()), {"value": ""}))["value"]


def year(entity: dict, name: str) -> tuple[int, int] | None:
    """The year, and how exact it is: 9 is the year itself, 8 the decade, 7 the century."""
    found = [value for value in values(entity, name) if isinstance(value, dict) and "time" in value]
    match = re.match(r"\+(\d+)-", found[0]["time"]) if found else None
    return (int(match[1]), found[0]["precision"]) if match else None


def when(work: dict) -> str:
    made = year(work, "P571")
    if not made or made[1] < 8:
        return ""
    return str(made[0]) if made[1] > 8 else f"{made[0] // 10 * 10}s"


def old(work: dict, makers: dict, now: int) -> bool:
    """Painted before 1850, or by artists who are all known to be dead for 70 years."""
    made = year(work, "P571")
    if made and made[1] >= 8 and made[0] < 1850:
        return True
    died = [year(makers.get(maker, {}), "P570") for maker in values(work, "P170")]
    return bool(died) and all(end and end[1] >= 9 and end[0] < now - 70 for end in died)


def pictures(home, names: list[str]) -> dict[str, tuple[str, str, str, str, int]]:
    """File name -> small picture, large picture, page, licence and long side, only for files that are free and large enough."""
    if not names:
        return {}
    answer = ask(home, COMMONS, action="query", titles="|".join(f"File:{name}" for name in names), prop="imageinfo", redirects=1,
                 iiprop="url|size|mime|extmetadata", iiurlwidth=500, iiextmetadatafilter="License|LicenseShortName")["query"]
    moved = {step["from"]: step["to"] for step in answer.get("normalized", []) + answer.get("redirects", [])}
    pages = {page["title"]: page["imageinfo"][0] for page in answer["pages"].values() if page.get("imageinfo")}
    out = {}
    for name in names:
        title = f"File:{name}"
        for _ in range(2):  # a tidied name, then a renamed file
            title = moved.get(title, title)
        info = pages.get(title)
        licence = {key: value["value"] for key, value in (info.get("extmetadata") or {}).items()} if info else {}
        if not info or licence.get("License") not in ("pd", "cc0") or info["mime"] != "image/jpeg":
            continue
        size = max(info["width"], info["height"])
        if size < SMALLEST:
            continue
        small = info["thumburl"]
        large = small.replace("/500px-", f"/{WIDE}px-") if info["width"] > WIDE else info["url"]
        out[name] = (small, large, info["descriptionurl"], licence.get("LicenseShortName") or "Public domain", size)
    return out
