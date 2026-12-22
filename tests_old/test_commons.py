"""The Commons art source (#85 slice 1): licence and author checks, one request at a time, the User-Agent, a 429 named.
A fake server replaces the shared HTTP opener: no test reaches the network."""
import email.message
import io
import json
import threading
import urllib.error
from pathlib import Path

import pytest

from wandbild import plugins
from wandbild.plugins import commons, http

FOLDER = Path(plugins.__file__).parent / "commons"


class Answer:
    def __init__(self, data: bytes):
        self.parts = [data]
        self.headers = email.message.Message()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read1(self, *args):
        return self.parts.pop(0) if self.parts else b""


def page(title="File:Wave.jpg", *, licence="pd", author="<a href='x'>Hokusai</a>", mime="image/jpeg",
         thumb="https://thumb.wikimedia.org/w/500px-Wave.jpg", name="Public domain"):
    meta = {"License": {"value": licence}, "LicenseShortName": {"value": name}, "Artist": {"value": author},
            "ObjectName": {"value": "The Wave"}}
    return {"title": title, "index": 1, "imageinfo": [{"mime": mime, "width": 3000, "height": 2000, "thumburl": thumb,
            "descriptionurl": "https://commons.wikimedia.org/wiki/File:Wave.jpg", "extmetadata": meta}]}


def pages(*items):
    return json.dumps({"query": {"pages": list(items)}}).encode()


@pytest.fixture
def server(monkeypatch):
    """Answers in order (bytes or an exception); records each request and how many ran at once."""
    script, seen, state = [], [], {"now": 0, "most": 0}
    guard = threading.Lock()

    def open_(request, timeout):
        with guard:
            state["now"] += 1
            state["most"] = max(state["most"], state["now"])
        try:
            seen.append(request)
            step = script.pop(0)
            if isinstance(step, BaseException):
                raise step
            return Answer(step)
        finally:
            with guard:
                state["now"] -= 1

    monkeypatch.setattr(http.OPENER, "open", open_)
    monkeypatch.setattr(http, "_kept", {})
    monkeypatch.setattr(http, "BACKOFF", 0.0)
    monkeypatch.setattr(commons.time, "sleep", lambda seconds: None)
    return script, seen, state


def test_the_folder_loads_as_an_art_source_that_the_runner_never_fetches():
    loaded = plugins.load(FOLDER)
    assert loaded.art and loaded.manifest.interval is None and loaded.manifest.sizes == []
    assert plugins.Runner([loaded]).plugins == {}
    assert "commons" in plugins.art_sources([loaded])
    assert set(loaded.manifest.hosts) >= {"commons.wikimedia.org", "upload.wikimedia.org"}


def test_a_search_gives_the_licence_author_credit_and_source(server):
    script, seen, _ = server
    script.append(pages(page()))
    [found] = commons.search({}, "Hokusai wave")
    assert found["author"] == "Hokusai" and found["licence"]["code"] == "pd"
    assert found["credit"] == "Hokusai, Public domain, via Wikimedia Commons"
    assert found["source"] == {"site": "commons", "id": "File:Wave.jpg", "url": "https://commons.wikimedia.org/wiki/File:Wave.jpg"}
    assert "gsrsearch=Hokusai+wave+filetype%3Abitmap" in seen[0].full_url


def test_a_category_and_a_file_title_use_their_own_queries(server):
    script, seen, _ = server
    script.extend([pages(), pages()])
    commons.search({}, "Category:Ukiyo-e")
    commons.search({}, "File:Wave.jpg")
    assert "generator=categorymembers" in seen[0].full_url and "gcmtitle=Category%3AUkiyo-e" in seen[0].full_url
    assert "titles=File%3AWave.jpg" in seen[1].full_url


def test_an_unknown_or_missing_licence_is_refused_never_guessed(server):
    script, _, _ = server
    script.append(pages(page("File:A.jpg", licence="cc-by-nd-4.0"), page("File:B.jpg", licence=""), page("File:C.jpg", licence="cc0"),
                        page("File:D.jpg", licence="pd-old-100")))
    assert [found["id"] for found in commons.search({}, "x")] == ["File:C.jpg", "File:D.jpg"]
    script.append(pages(page(licence="cc-by-nd-4.0")))
    with pytest.raises(commons.Refused, match="licence"):
        commons.item({}, "File:Wave.jpg")


@pytest.mark.parametrize("code", ["cc-by-4.0", "cc-by-sa-3.0", "cc-by-nc-2.0", "cc-by-3.0-at", "cc-by-sa-2.5-nl", "cc-by-nc-4.0"])
def test_cc_by_by_sa_and_by_nc_are_taken_with_their_credit_line(server, code):
    script, _, _ = server
    script.append(pages(page(licence=code)))
    found = commons.search({}, "x")[0]
    assert found["licence"]["code"] == code and found["credit"].startswith("Hokusai, ") and found["credit"].endswith("via Wikimedia Commons")


@pytest.mark.parametrize("code", ["cc-by-nd-4.0", "cc-by-nc-nd-3.0", "cc-by-nc-sa-4.0", "cc-by-4", "cc-by-sa", "cc-by-4.0-x", "cc-by-nc-sa-2.0-de", "cc-zero"])
def test_nd_nc_sa_and_malformed_codes_are_still_refused(server, code):
    script, _, _ = server
    script.append(pages(page(licence=code)))
    assert commons.search({}, "x") == []
    script.append(pages(page(licence=code)))
    with pytest.raises(commons.Refused, match="licence"):
        commons.item({}, "File:Wave.jpg")


@pytest.mark.parametrize("author", ["", "  <b> </b> ", "Unknown author"])
def test_a_missing_author_is_refused(server, author):
    script, _, _ = server
    script.append(pages(page(author=author)))
    assert commons.search({}, "x") == []
    script.append(pages(page(author=author)))
    with pytest.raises(commons.Refused, match="author"):
        commons.item({}, "File:Wave.jpg")


def test_a_file_that_is_not_a_picture_is_left_out(server):
    script, _, _ = server
    script.append(pages(page(mime="application/pdf"), page("Category:Not a file")))
    assert commons.search({}, "x") == []


def test_item_downloads_the_bounded_picture_only_from_commons_hosts(server):
    script, seen, _ = server
    script.extend([pages(page()), b"\xff\xd8jpeg"])
    found = commons.item({}, "File:Wave.jpg")
    assert found["bytes"] == b"\xff\xd8jpeg" and "iiurlwidth=1920" in seen[0].full_url
    assert seen[1].full_url == "https://thumb.wikimedia.org/w/500px-Wave.jpg"
    script.append(pages(page(thumb="https://evil.example/pic.jpg")))
    with pytest.raises(ValueError, match="Commons host"):
        commons.item({}, "File:Wave.jpg")
    assert len(seen) == 3  # the second answer's picture was never asked for


def test_every_request_sends_our_user_agent(server):
    script, seen, _ = server
    script.extend([pages(page()), b"x"])
    commons.item({}, "File:Wave.jpg")
    for request in seen:
        agent = request.get_header("User-agent")
        assert agent.startswith("Wandbild/") and "github.com/Ulef1005/wandbild" in agent


def test_one_request_runs_at_a_time(server):
    script, _, state = server
    script.extend([pages(page())] * 6)
    threads = [threading.Thread(target=commons.search, args=({}, f"q{n}")) for n in range(6)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert state["most"] == 1 and not script


def test_a_retry_wait_never_holds_the_lock(server, monkeypatch):
    script, _, _ = server
    held = []
    monkeypatch.setattr(commons.time, "sleep", lambda seconds: held.append(commons._one.locked()))
    script.extend([urllib.error.URLError("down"), urllib.error.URLError("down"), pages(page())])
    assert len(commons.search({}, "x")) == 1
    assert held == [False, False]


def test_entity_encoded_markup_does_not_come_back_as_markup(server):
    script, _, _ = server
    script.append(pages(page(author="&lt;img src=x onerror=alert(1)&gt;Painter &amp; Son")))
    [found] = commons.search({}, "x")
    assert "<" not in found["author"] and ">" not in found["credit"] and found["author"].endswith("Painter & Son")


def test_a_link_or_picture_that_is_not_https_on_commons_is_dropped(server):
    script, _, _ = server
    bad = page(thumb="https://evil.example/p.jpg")
    bad["imageinfo"][0]["extmetadata"]["LicenseUrl"] = {"value": "javascript:alert(1)"}
    script.append(pages(bad))
    [found] = commons.search({}, "x")
    assert found["thumb"] == "" and found["licence"]["url"] == ""


def test_a_odd_page_is_left_out_and_the_rest_stays(server):
    script, _, _ = server
    odd = [{"title": "File:A.jpg", "imageinfo": {}}, {"title": "File:B.jpg", "imageinfo": [{"mime": "image/jpeg", "extmetadata": []}]},
           {"title": "File:C.jpg", "index": "x", "imageinfo": "no"}, page("File:D.jpg")]
    script.append(pages(*odd))
    assert [found["id"] for found in commons.search({}, "x")] == ["File:D.jpg"]


def test_item_takes_a_lower_case_file_prefix(server):
    script, seen, _ = server
    script.extend([pages(page()), b"x"])
    assert commons.item({}, "file:Wave.jpg")["id"] == "File:Wave.jpg" and "titles=File%3AWave.jpg" in seen[0].full_url


def test_a_429_is_named(server):
    script, _, _ = server
    message = email.message.Message()
    message["Retry-After"] = "9999"
    script.append(urllib.error.HTTPError("https://commons.wikimedia.org/w/api.php", 429, "slow down", message, io.BytesIO(b"")))
    with pytest.raises(http.RateLimited, match="Commons asks us to wait"):
        commons.search({}, "x")


def test_an_api_error_and_an_empty_search_text_raise(server):
    script, _, _ = server
    script.append(json.dumps({"error": {"code": "cirrussearch-too-busy-error"}}).encode())
    with pytest.raises(http.HTTPFailed, match="try again later"):
        commons.search({}, "x")
    with pytest.raises(ValueError, match="nothing to search"):
        commons.search({}, "  ")
