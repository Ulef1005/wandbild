"""The museums in Europe, with made-up answers in the shape that Wikidata and Wikimedia Commons use."""
import urllib.parse
from datetime import datetime

import pytest

from wandbild import kit

BELVEDERE, PRADO = "Q303139", "Q160112"


def says(value, rank="normal"):
    return {"rank": rank, "mainsnak": {"snaktype": "value", "datavalue": {"value": value}}}


def time(year, precision=9):
    return says({"time": f"+{year:04}-00-00T00:00:00Z", "precision": precision})


def painting(file, *, made=None, by="Q50", at=BELVEDERE, name="Waves"):
    claims = {"P18": [says(file)], "P195": [says({"id": at})], "P170": [says({"id": by})] if by else
              [{"rank": "normal", "mainsnak": {"snaktype": "somevalue"}}]}
    return {"labels": {"en": {"value": name}}, "claims": claims | ({"P571": [made]} if made else {})}


def file(name, licence="pd", wide=3000, high=2000, mime="image/jpeg"):
    return {"title": f"File:{name}", "imageinfo": [{
        "width": wide, "height": high, "mime": mime, "url": f"https://up.example/{name}", "descriptionurl": f"https://commons.example/{name}",
        "thumburl": f"https://up.example/thumb/{name}/500px-{name}?x=1",
        "extmetadata": {"License": {"value": licence}, "LicenseShortName": {"value": "Public domain"}}}]}


class Net(kit.Search):
    def __init__(self, works, files, page=0, museums=(BELVEDERE, PRADO), **more):
        super().__init__(page, museums, now=datetime(2026, 12, 23), language="en")
        self.works, self.pages, self.extra, self.asked = works, files, more, []

    def json(self, url, headers=None):
        words = {key: value[0] for key, value in urllib.parse.parse_qs(urllib.parse.urlsplit(url).query).items()}
        self.asked.append(words)
        if words.get("list") == "search":
            return {"query": {"search": [{"title": number} for number in self.works]}} | self.extra.get("search", {})
        if words["action"] == "wbgetentities":
            makers = {"Q50": {"labels": {"en": {"value": "An Old Master"}}, "claims": {"P570": [time(1900)]}},
                      "Q51": {"labels": {"en": {"value": "A Modern One"}}, "claims": {"P570": [time(1960)]}},
                      "Q52": {"labels": {"en": {"value": "Still Alive"}}, "claims": {}}}
            return {"entities": {number: (self.works | makers)[number] for number in words["ids"].split("|")}}
        return {"query": {"pages": {str(i): page for i, page in enumerate(self.pages)}} | self.extra.get("moved", {})}


def ask(net, words="sea"):
    return kit.add_ons("art")["europe"].make(words, net)


def test_a_work_comes_with_its_museum_and_licence(home):
    net = Net({"Q1": painting("a.jpg", made=time(1890), at=PRADO)}, [file("a.jpg", wide=9000)], search={"continue": {}})
    assert ask(net) == [kit.Work("Q1", "Waves", "An Old Master", "1890", "https://up.example/thumb/a.jpg/500px-a.jpg?x=1",
                                 "https://up.example/thumb/a.jpg/3840px-a.jpg?x=1", "https://commons.example/a.jpg", "Public domain",
                                 "Prado, Madrid")]
    assert net.more and len(net.asked) == 4


@pytest.mark.parametrize("change", [{"licence": "cc-by-sa-4.0"}, {"licence": ""}, {"mime": "image/tiff"}, {"wide": 900, "high": 1500}])
def test_a_file_that_is_not_free_or_too_small_is_left_out(home, change):
    works = {"Q1": painting("a.jpg", made=time(1700)), "Q2": painting("b.jpg", made=time(1700))}
    assert [work.id for work in ask(Net(works, [file("a.jpg", **change), file("b.jpg", licence="cc0")]))] == ["Q2"]


@pytest.mark.parametrize("by, made, free", [
    ("Q50", None, True), ("Q51", time(1930), False), ("Q52", None, False), (None, time(1620), True), (None, time(1900), False),
    (None, time(1801, 7), False)])  # only "19th century" is known: that can be 1899
def test_a_work_that_may_be_protected_in_europe_is_left_out(home, by, made, free):
    assert bool(ask(Net({"Q1": painting("a.jpg", by=by, made=made)}, [file("a.jpg")]))) is free


def test_a_file_without_any_facts_leaves_the_others(home):
    works = {number: painting(f"{number}.jpg", made=time(1700)) for number in ("Q1", "Q2", "Q3")}
    files = [file(f"{number}.jpg") for number in works]
    del files[0]["imageinfo"][0]["extmetadata"]
    files[1]["imageinfo"][0]["extmetadata"] = None
    assert [work.id for work in ask(Net(works, files))] == ["Q3"]


def test_a_renamed_file_is_found(home):
    net = Net({"Q1": painting("a_b.jpg", made=time(1700))}, [file("New.jpg")], moved={
        "normalized": [{"from": "File:a_b.jpg", "to": "File:A b.jpg"}], "redirects": [{"from": "File:A b.jpg", "to": "File:New.jpg"}]})
    assert ask(net)[0].image == "https://up.example/New.jpg"


def test_only_museums_that_are_on_are_asked_and_signs_do_nothing(home):
    net = Net({}, [], page=2, museums=(PRADO,))
    assert ask(net, '-sea haswbstatement:P31="Q5"') == [] and not net.more
    search = net.asked[0]
    assert search["srsearch"] == "sea haswbstatement P31 Q5 haswbstatement:P31=Q3305213 haswbstatement:P18 haswbstatement:P195=Q160112"
    assert search["sroffset"] == "48"
    ask(both := Net({}, []))
    assert both.asked[0]["srsearch"].endswith(" haswbstatement:P195=Q303139|P195=Q160112")  # Wikidata's way to say "or"
    assert ask(Net({}, [], museums=())) == [] and ask(quiet := Net({}, []), "-:!") == [] and quiet.asked == []


def test_every_museum_is_listed_once():
    europe = kit.add_ons("art")["europe"].museums
    assert len({museum.id for museum in europe}) == len({museum.name for museum in europe}) == len(europe) == 27
    assert all(museum.country for source in kit.add_ons("art").values() for museum in source.museums)


def met_object(number):
    return {"objectID": number, "title": "Waves", "artistDisplayName": "An Old Master", "objectDate": "1890",
            "primaryImageSmall": f"https://met.example/{number}-small.jpg", "primaryImage": f"https://met.example/{number}.jpg",
            "objectURL": f"https://met.example/art/{number}", "isPublicDomain": True}


class MetNet(kit.Search):
    def __init__(self, ids, objects):
        super().__init__(0, (), now=datetime(2026, 12, 23), language="en")
        self.ids, self.objects = ids, objects

    def json(self, url, headers=None):
        if "/search?" in url:
            return {"objectIDs": self.ids, "total": len(self.ids)}
        item = self.objects[int(url.rsplit("/", 1)[-1])]
        if isinstance(item, Exception):
            raise item
        return item


def test_met_raises_when_every_object_request_fails(home):
    net = MetNet([1, 2], {1: OSError("met down"), 2: OSError("met down")})
    with pytest.raises(OSError, match="met down"):
        kit.add_ons("art")["met"].make("sea", net)


def test_met_returns_other_works_when_some_object_requests_fail(home):
    net = MetNet([1, 2], {1: OSError("gone"), 2: met_object(2)})
    assert [work.id for work in kit.add_ons("art")["met"].make("sea", net)] == ["2"]


def test_met_raises_when_every_object_answer_is_empty(home):
    net = MetNet([1, 2], {1: None, 2: {}})
    with pytest.raises(OSError):
        kit.add_ons("art")["met"].make("sea", net)


def test_met_raises_error_when_other_object_answers_are_empty(home):
    net = MetNet([1, 2], {1: None, 2: OSError("met down")})
    with pytest.raises(OSError, match="met down"):
        kit.add_ons("art")["met"].make("sea", net)


def test_met_returns_other_works_when_some_object_answers_are_empty(home):
    net = MetNet([1, 2, 3], {1: None, 2: {}, 3: met_object(3)})
    assert [work.id for work in kit.add_ons("art")["met"].make("sea", net)] == ["3"]
