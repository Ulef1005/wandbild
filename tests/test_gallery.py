"""The plug-in gallery (#88): every plug-in folder once, a broken one as a red card, never through compose."""
import pkgutil
from pathlib import Path

from fastapi.testclient import TestClient

from wandbild import gallery, plugins
from test_plugins import add, folder  # noqa: F401 - the fixture is used by name

AUTH = {"Authorization": "Bearer test-token"}


def test_every_real_plugin_folder_appears_once_and_loads():
    page, broken = gallery.build()
    assert broken == []  # a broken sample or manifest fails this check, and so CI
    names = [info.name for info in pkgutil.iter_modules([str(Path(plugins.__file__).parent)])
             if info.ispkg and not info.name.startswith("_")]
    found = gallery.cards()
    assert [card.name for card in found] == sorted(names) and len(names) >= 3
    assert "_template" not in [card.name for card in found]
    for card in found:
        assert page.count(f"<h2>{card.name}</h2>") == 1
        checked = plugins.load(Path(plugins.__file__).parent / card.name).manifest
        assert card.sizes == list(checked.sizes) and card.hosts == list(checked.hosts)
        assert card.reads == list(checked.reads)


def test_a_card_shows_sizes_hosts_reads_and_the_sample(folder):
    root, package = folder
    add(root, "news", "return {}", sample={"title": "Schnee <b>", "items": [{"n": 1}], "empty": []},
        sizes=["cell", "wide"], hosts=["example.org"])
    add(root, "board", "return {}", args="settings, now, inputs", reads=["news"])
    page, broken = gallery.build(root, package)
    assert broken == []
    news = next(card for card in gallery.cards(root, package) if card.name == "news")
    assert news.sizes == ["cell", "wide"] and news.hosts == ["example.org"]
    assert news.lines == ['title: "Schnee <b>"', "items[0].n: 1", "empty: []"]
    assert '<span class="size">cell</span><span class="size">wide</span>' in page
    assert "<b>Hosts:</b> example.org" in page and "<b>Reads:</b> news" in page
    assert "Schnee &lt;b&gt;" in page and "Schnee <b>" not in page  # escaped


def test_a_broken_sample_is_a_red_card_and_a_failing_check(folder):
    root, package = folder
    add(root, "good", "return {}")
    add(root, "bad", "return {}")
    (root / "bad" / "sample.json").write_text("[1, 2]")
    add(root, "crash", "return {}", extra="raise SystemExit(3)")
    page, broken = gallery.build(root, package)
    assert broken == ["bad", "crash"]
    assert page.count('class="card broken"') == 2 and "sample.json is not an object" in page
    assert "<h2>good</h2>" in page and "3 plug-ins, 2 broken" in page


def test_a_long_sample_is_cut(folder):
    root, package = folder
    add(root, "big", "return {}", sample={f"k{i}": i for i in range(gallery.MAX_LINES + 5)})
    card = gallery.cards(root, package)[0]
    assert len(card.lines) == gallery.MAX_LINES + 1 and card.lines[-1] == "… 5 more lines"


def test_the_gallery_never_composes(monkeypatch):
    from wandbild import compose

    def refuse(*args, **kwargs):
        raise AssertionError("the gallery went through compose")
    for name in dir(compose):
        if callable(getattr(compose, name)) and not name.startswith("_") and not isinstance(getattr(compose, name), type):
            monkeypatch.setattr(compose, name, refuse, raising=False)
    gallery.build()
    assert "compose" not in Path(gallery.__file__).read_text().split('"""', 2)[2]


def test_the_route_needs_the_token_and_serves_the_page():
    from wandbild.app import app
    with TestClient(app) as client:
        assert client.get("/preview/gallery").status_code in (401, 403)
        response = client.get("/preview/gallery", headers=AUTH)
    assert response.status_code == 200 and response.headers["content-type"].startswith("text/html")
    assert "Plug-in gallery" in response.text
