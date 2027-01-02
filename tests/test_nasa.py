"""NASA's Image and Video Library, with made-up answers only."""
import urllib.parse
from datetime import datetime

import pytest

from wandbild import kit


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
    def __init__(self, items, total_hits=None, page=0):
        super().__init__(page, (), now=datetime(2026, 12, 23), language="en")
        self.items = items
        self.total_hits = len(items) if total_hits is None else total_hits
        self.urls = []

    def json(self, url, headers=None):
        self.urls.append(url)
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


@pytest.mark.parametrize("changes", [
    {"description": "Nebula view. Credit: ESA"},
    {"description": "Copyright holder Example. Credit: NASA"},
    {"keywords": ("Earth", "NASA logo")},
    {"canonical": False},
    {"description": "Sunset over the sea.", "photographer": "Jane Doe"},
])
def test_unowned_or_incomplete_records_are_skipped(home, changes):
    assert ask(Net([make_item(**changes)])) == []


def test_all_skipped_records_together_return_empty_list(home):
    items = [
        make_item(nasa_id="esa1", description="Nebula view. Credit: ESA"),
        make_item(nasa_id="copy1", description="Copyright holder Example. Credit: NASA"),
        make_item(nasa_id="logo1", keywords=("Earth", "logo")),
        make_item(nasa_id="nocan1", canonical=False),
        make_item(nasa_id="anon1", description="Sunset over the sea.", photographer="Jane Doe"),
    ]
    assert ask(Net(items)) == []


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
