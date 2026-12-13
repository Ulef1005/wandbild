"""GET /api/v1/displays/{id}/screen: the web screen's page (#52 slice 3). The browser check is done by hand and recorded
in the pull request."""
from contextlib import closing

from fastapi.testclient import TestClient

from wandbild import callers, store
from wandbild.app import app


def test_the_page_is_served_without_a_login_and_never_cached():
    with TestClient(app) as client:
        found = client.get("/api/v1/displays/7/screen")
    assert found.status_code == 200 and found.headers["content-type"].startswith("text/html")
    assert found.headers["cache-control"] == "no-store" and found.headers["referrer-policy"] == "no-referrer"


def test_the_response_holds_no_token_and_no_id():
    store.migrate()
    store.seed({"tvs": []})
    with closing(store.connect()) as connection, connection:
        connection.execute("INSERT INTO tvs(name, address, model, adapter, resolution) VALUES ('F', 'web:F', 'm', 'web', 'r')")
    token = callers.add("flur", "display", tv_id=1)
    with TestClient(app) as client:
        body = client.get(f"/api/v1/displays/4242/screen?token={token}").text
    assert len(body) > 500 and "location.hash" in body and token not in body and "4242" not in body


def test_the_script_reads_the_fragment_and_sends_the_header_and_the_etag():
    with TestClient(app) as client:
        body = client.get("/api/v1/displays/1/screen").text
    for needed in ("location.hash", "Authorization", "If-None-Match", "no-referrer", "/picture"):
        assert needed in body, needed
    assert "localStorage" not in body and "document.cookie" not in body  # the token stays in memory


def test_the_page_makes_no_other_request_and_loads_nothing_remote():
    with TestClient(app) as client:
        body = client.get("/api/v1/displays/1/screen").text
    assert body.count("fetch(") == 1 and "http://" not in body and "https://" not in body and "//" not in body.replace("// ", "")
    assert "<script src" not in body and "<link" not in body


def test_a_query_token_on_the_page_route_changes_nothing():
    with TestClient(app) as client:
        assert client.get("/api/v1/displays/1/screen?token=x").status_code == 200
