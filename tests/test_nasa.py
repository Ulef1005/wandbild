"""NASA's Image and Video Library, with made-up answers only."""
import logging
import urllib.parse
from datetime import datetime

import pytest

from wandbild import kit
from wandbild.art import nasa as nasa_module


def make_item(
    nasa_id="PIA001",
    title="Earth from orbit",
    description="Blue planet above the horizon. Credit: NASA",
    photographer="James Blair - NASA - JSC",
    date_created="2020-05-01T12:00:00Z",
    keywords=("Earth", "space"),
    width=4096,
    height=2160,
    canonical=True,
    preview=True,
):
    data = {
        "nasa_id": nasa_id,
        "title": title,
        "description": description,
        "photographer": photographer,
        "date_created": date_created,
        "keywords": list(keywords),
    }
    links = []
    if preview:
        links.append({"rel": "preview", "href": f"https://images-assets.nasa.gov/image/{nasa_id}/thumb.jpg"})
    if canonical:
        links.append({
            "rel": "canonical",
            "href": f"https://images-assets.nasa.gov/image/{nasa_id}/orig.jpg",
            "width": width,
            "height": height,
        })
    return {"data": [data], "links": links}


class Net(kit.Search):
    def __init__(self, items, total_hits=None, page=0, answer=None):
        super().__init__(page, (), now=datetime(2026, 12, 23), language="en")
        self.items = items
        self.total_hits = len(items) if total_hits is None else total_hits
        self.answer = answer
        self.urls = []

    def json(self, url, headers=None):
        self.urls.append(url)
        if self.answer is not None:
            return self.answer
        return {"collection": {"metadata": {"total_hits": self.total_hits}, "items": self.items}}


def ask(net, words="earth"):
    return kit.add_ons("art")["nasa"].make(words, net)


def test_source_is_registered():
    source = kit.add_ons("art")["nasa"]
    assert source.name == "NASA pictures"


def test_nasa_credited_record_returns_work(home):
    net = Net([make_item(
        nasa_id="iss063e001",
        title="  Earth   at   night  ",
        description="City lights along the coast. Credit: NASA",
        photographer="James Blair - NASA - JSC",
        date_created="2020-05-01T12:34:56Z",
        width=2784,
        height=4176,
    )])
    assert ask(net) == [kit.Work(
        "iss063e001",
        "Earth at night",
        "James Blair - NASA - JSC",
        "2020-05-01",
        "https://images-assets.nasa.gov/image/iss063e001/thumb.jpg",
        "https://images-assets.nasa.gov/image/iss063e001/orig.jpg",
        "https://images.nasa.gov/details/iss063e001",
        "NASA media usage guidelines",
        "NASA",
        pixels=4176,
    )]


@pytest.mark.parametrize("credit", [
    "NASA",
    "NASA/GSFC",
    "NASA/JSC",
    "NASA/KSC",
    "NASA/MSFC",
    "NASA/ARC",
    "NASA/LaRC",
    "NASA/GRC",
    "NASA/SSC",
    "NASA/HQ",
    "NASA/JPL",
    "NASA/JPL-Caltech",
    "nasa / larc",
    "NASA / JPL-Caltech",
])
def test_allowed_credit_texts_are_kept(home, credit):
    net = Net([make_item(description=f"Deep space view. Credit: {credit}")])
    works = ask(net)
    assert len(works) == 1
    assert works[0].credit == credit


@pytest.mark.parametrize("description", [
    "Nebula view. Credit: ESA",
    "Nebula view. Credit: NASA and ESA",
    "Nebula view. Credit: NASA, ESA",
    "Nebula view. Credit: NASA, JPL",
    "Nebula view. Credit: NASA/ESA",
    "Nebula view. Credit: NASA / ESA",
    "Nebula view. Credit: NASA/Caltech",
    "Nebula view. Credit: Caltech",
    "Nebula view. Credit: JPL-Caltech",
    "Nebula view. Credit: NASA/JPL-Caltech/ASU",
    "Nebula view. Credit: NASA/GSFC/ESA",
    "Nebula view. Credit: ",
    "Nebula view. Credit: Not NASA",
    "Nebula view. Credit: non-NASA",
    "Nebula view. Credit: ESA. Credit: NASA",
    "Nebula view. Credit: NASA. Credit: ESA",
    "Image Credit: NASA/GSFC\nPhoto Credit: NASA/ESA",
    "Copyright holder Example. Credit: NASA",
    "Courtesy of Example. Credit: NASA",
])
def test_non_nasa_and_co_credit_records_are_skipped(home, description):
    assert ask(Net([make_item(description=description)])) == []


def test_multiple_nasa_credits_are_allowed(home):
    net = Net([make_item(description="Image Credit: NASA/JPL-Caltech\nPhoto Credit: NASA/GSFC")])
    works = ask(net)
    assert len(works) == 1
    assert works[0].credit == "NASA/JPL-Caltech"


@pytest.mark.parametrize("photographer", [
    "NASA",
    "NASA/GSFC",
    "NASA / LaRC",
    "NASA/JPL-Caltech",
    "James Blair - NASA - JSC",
    "Bill Ingalls - NASA - HQ",
])
def test_photographer_credit_kept_without_credit_line(home, photographer):
    net = Net([make_item(description="Sunset over the sea.", photographer=photographer)])
    works = ask(net)
    assert len(works) == 1
    assert works[0].credit == photographer


@pytest.mark.parametrize("photographer", [
    "",
    "Jane Doe",
    "Not NASA",
    "non-NASA",
    "Not NASA - NASA - JSC",
    "non-NASA - NASA - JSC",
    "NASA/ESA",
    "NASA and ESA",
    "NASA, ESA",
    "James Blair - NASA - ESA",
    "James Blair - ESA - JSC",
    "James Blair - nasa - JSC",
])
def test_non_nasa_photographer_without_credit_line_is_skipped(home, photographer):
    assert ask(Net([make_item(description="Sunset over the sea.", photographer=photographer)])) == []


@pytest.mark.parametrize("changes", [
    {"title": "NASA logo on rocket"},
    {"title": "Mission insignia"},
    {"title": "Apollo emblem"},
    {"keywords": ("Earth", "NASA logo")},
    {"keywords": ("Earth", "insignia")},
    {"keywords": ("Earth", "emblem")},
    {"description": "NASA logotype displayed on the wall. Credit: NASA"},
    {"description": "Patch with mission INSIGNIA. Credit: NASA"},
    {"description": "Close-up of the emblem. Credit: NASA"},
    {"canonical": False},
    {"preview": False},
])
def test_unowned_or_incomplete_records_are_skipped(home, changes):
    assert ask(Net([make_item(**changes)])) == []


@pytest.mark.parametrize("title", [
    "History of mission logos",
    "An emblematic view of Earth",
])
def test_partial_protected_word_matches_are_allowed(home, title):
    works = ask(Net([make_item(title=title)]))
    assert len(works) == 1
    assert works[0].title == title


def test_all_skipped_records_together_return_empty_list(home):
    items = [
        make_item(nasa_id="esa1", description="Nebula view. Credit: ESA"),
        make_item(nasa_id="copy1", description="Copyright holder Example. Credit: NASA"),
        make_item(nasa_id="logo1", keywords=("Earth", "logo")),
        make_item(nasa_id="nocan1", canonical=False),
        make_item(nasa_id="noprev1", preview=False),
        make_item(nasa_id="anon1", description="Sunset over the sea.", photographer="Jane Doe"),
    ]
    assert ask(Net(items)) == []


def test_malformed_items_are_skipped_without_raising(home):
    valid = make_item(nasa_id="good1")
    no_links = make_item(nasa_id="nolinks")
    del no_links["links"]
    bad_links = make_item(nasa_id="badlinks")
    bad_links["links"] = "not a list"
    bad_title = make_item(nasa_id="badtitle", title=12345)
    no_title = make_item(nasa_id="notitle")
    del no_title["data"][0]["title"]
    items = [
        "not a dict",
        None,
        {"data": None},
        {"data": []},
        no_links,
        bad_links,
        make_item(nasa_id="badw", width="4096"),
        make_item(nasa_id="badh", height=2160.5),
        make_item(nasa_id="boolw", width=True),
        bad_title,
        no_title,
        valid,
    ]
    works = ask(Net(items))
    assert [work.id for work in works] == ["good1"]


def test_exception_in_one_item_is_skipped_and_logged(home, monkeypatch, caplog):
    original_work = nasa_module._work

    def flaky_work(item):
        if item["data"][0]["nasa_id"] == "boom":
            raise KeyError("simulated")
        return original_work(item)

    monkeypatch.setattr(nasa_module, "_work", flaky_work)
    items = [make_item(nasa_id="boom"), make_item(nasa_id="ok1")]
    with caplog.at_level(logging.WARNING, logger=nasa_module.__name__):
        works = nasa_module.nasa("earth", Net(items))
    assert [work.id for work in works] == ["ok1"]
    assert len(caplog.records) == 1


@pytest.mark.parametrize("answer", [
    {},
    {"collection": {}},
    {"collection": {"items": "not a list"}},
    {"collection": {"items": None}},
    None,
])
def test_missing_or_malformed_collection_returns_empty_and_clears_more(home, answer):
    net = Net([], answer=answer)
    net.more = True
    assert ask(net) == []
    assert net.more is False


def test_pixels_boundary_3839_and_3840(home):
    items = [
        make_item(nasa_id="under", width=3839, height=2000),
        make_item(nasa_id="exact", width=2000, height=3840),
    ]
    works = ask(Net(items))
    assert [(work.id, work.pixels) for work in works] == [("under", 3839), ("exact", 3840)]


def test_paging_query_and_more_flag(home):
    net_more = Net([make_item()], total_hits=49, page=0)
    assert len(ask(net_more, "mars")) == 1
    assert net_more.more is True
    assert len(net_more.urls) == 1
    query = urllib.parse.parse_qs(urllib.parse.urlsplit(net_more.urls[0]).query)
    assert query == {"q": ["mars"], "media_type": ["image"], "page": ["1"], "page_size": ["24"]}

    net_done = Net([make_item()], total_hits=24, page=0)
    assert len(ask(net_done, "mars")) == 1
    assert net_done.more is False

    net_page_two = Net([make_item()], total_hits=49, page=1)
    assert len(ask(net_page_two, "mars")) == 1
    query_two = urllib.parse.parse_qs(urllib.parse.urlsplit(net_page_two.urls[0]).query)
    assert query_two["page"] == ["2"]
    assert net_page_two.more is True
