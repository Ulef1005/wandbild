"""The art settings routes (#23 slice 2). Every value here is invented."""
from contextlib import closing

from fastapi.testclient import TestClient

from wandbild import artsettings, callers, displaysetup, store
from wandbild.app import app

ADMIN = {"Authorization": "Bearer test-token"}
HOUSE = "/api/v1/art-settings"


def family():
    return {"Authorization": f"Bearer {callers.add('mama', 'family')}"}


def display(name=None):
    name = name or f"Flur {len(store.tvs())}"
    return displaysetup.create(name, "web", "1920x1080")[0]["id"]


def null(client, tv):
    return client.put(own(tv), headers={**ADMIN, "Content-Type": "application/json"}, content="null")


def own(tv):
    return f"/api/v1/displays/{tv}/art-settings"


def test_nothing_saved_gives_the_defaults_as_shared():
    with TestClient(app) as client:
        assert client.get(HOUSE, headers=ADMIN).json() == {"settings": artsettings.defaults(), "own": False}
        tv = display()
        assert client.get(own(tv), headers=family()).json() == {"settings": artsettings.defaults(), "own": False}


def test_the_house_keeps_what_is_sent_over_what_holds():
    with TestClient(app) as client:
        first = client.put(HOUSE, headers=ADMIN, json={"wall": "white", "label": {"photos": False}})
        assert first.status_code == 200 and first.json()["own"] is False
        second = client.put(HOUSE, headers=ADMIN, json={"art_full": "white-wall"}).json()["settings"]
        assert second["wall"] == "white" and second["art_full"] == "white-wall" and second["label"]["photos"] is False
        assert client.get(HOUSE, headers=ADMIN).json()["settings"] == second


def test_a_display_has_its_own_until_null_gives_it_back():
    with TestClient(app) as client:
        tv, other = display(), display()
        client.put(HOUSE, headers=ADMIN, json={"wall": "warm-grey"})
        made = client.put(own(tv), headers=ADMIN, json={"shadow_box": False}).json()
        assert made["own"] is True and made["settings"]["shadow_box"] is False and made["settings"]["wall"] == "warm-grey"
        assert client.get(own(other), headers=ADMIN).json()["own"] is False
        client.put(HOUSE, headers=ADMIN, json={"wall": "white"})
        assert client.get(own(tv), headers=ADMIN).json()["settings"]["wall"] == "warm-grey"
        back = null(client, tv)
        assert back.status_code == 200 and back.json() == {"settings": client.get(HOUSE, headers=ADMIN).json()["settings"], "own": False}


def test_what_cannot_be_kept_is_422_and_stores_nothing():
    with TestClient(app) as client:
        tv = display()
        for body in ({"frame": "carved"}, {"wall": "red"}, {"colour": "x"}, {"label": {"stamps": True}}):
            assert client.put(HOUSE, headers=ADMIN, json=body).status_code == 422
            assert client.put(own(tv), headers=ADMIN, json=body).status_code == 422
        assert client.get(HOUSE, headers=ADMIN).json() == {"settings": artsettings.defaults(), "own": False}
        assert client.get(own(tv), headers=ADMIN).json()["own"] is False


def test_a_display_that_is_not_there_is_404_and_a_retired_one_too():
    with TestClient(app) as client:
        assert client.get(own(99), headers=ADMIN).status_code == 404
        assert client.put(own(99), headers=ADMIN, json={"wall": "white"}).status_code == 404
        assert null(client, 99).status_code == 404
        tv = display()
        with closing(store.connect()) as connection, connection:
            connection.execute("UPDATE tvs SET retired_at = '2026-12-14T10:00:00+01:00' WHERE id = ?", (tv,))
        assert client.get(own(tv), headers=ADMIN).status_code == 404
        assert client.get(own(0), headers=ADMIN).status_code == 422


def test_family_reads_and_cannot_write_and_a_stranger_gets_nothing():
    with TestClient(app) as client:
        tv = display()
        mama = family()
        assert client.get(HOUSE, headers=mama).status_code == 200
        assert client.put(HOUSE, headers=mama, json={"wall": "white"}).status_code == 403
        assert client.put(own(tv), headers={**mama, "Content-Type": "application/json"}, content="null").status_code == 403
        assert client.get(HOUSE).status_code in (401, 403)


def test_a_damaged_row_is_503_not_passed_on():
    with TestClient(app) as client:
        tv = display()
        with closing(store.connect()) as connection, connection:
            connection.execute("UPDATE tvs SET art_settings = ? WHERE id = ?", ('{"wall": "wood"}', tv))
            connection.execute("INSERT INTO art(id, rules, settings, updated_at) VALUES (1, '{}', 'not json', 'x')")
        assert client.get(own(tv), headers=ADMIN).status_code == 503
        assert client.get(HOUSE, headers=ADMIN).status_code == 503
        assert client.put(HOUSE, headers=ADMIN, json={"wall": "white"}).status_code == 200  # a write replaces it
        assert client.get(HOUSE, headers=ADMIN).json()["settings"]["wall"] == "white"


def test_an_empty_stored_object_counts_as_none_and_the_row_artrules_made_is_read_too():
    with TestClient(app) as client:
        tv = display()
        with closing(store.connect()) as connection, connection:
            connection.execute("INSERT INTO art(id, rules, settings, updated_at) VALUES (1, '{}', '{}', 'x')")
            connection.execute("UPDATE tvs SET art_settings = '{}' WHERE id = ?", (tv,))
        assert client.get(own(tv), headers=ADMIN).json() == {"settings": artsettings.defaults(), "own": False}
        assert client.put(HOUSE, headers=ADMIN, json={"wall": "white"}).status_code == 200
        assert client.get(HOUSE, headers=ADMIN).json()["settings"]["wall"] == "white"


def test_a_damaged_own_row_is_replaced_by_a_write_and_cleared_by_null():
    with TestClient(app) as client:
        tv, other = display(), display()
        with closing(store.connect()) as connection, connection:
            connection.execute("UPDATE tvs SET art_settings = ? WHERE id IN (?, ?)", ('{"wall": "wood"}', tv, other))
        assert client.get(own(tv), headers=ADMIN).status_code == 503
        assert client.put(own(tv), headers=ADMIN, json={"wall": "white"}).json()["settings"]["wall"] == "white"
        back = null(client, other)
        assert back.status_code == 200 and back.json()["own"] is False


def test_a_bad_body_is_422_before_the_display_or_the_stored_row_is_looked_at():
    with TestClient(app) as client:
        assert client.put(own(99), headers=ADMIN, json={"wall": "red"}).status_code == 422
        tv = display()
        with closing(store.connect()) as connection, connection:
            connection.execute("UPDATE tvs SET art_settings = 'x' WHERE id = ?", (tv,))
        assert client.put(own(tv), headers=ADMIN, json={"bogus": True}).status_code == 422


def test_a_reset_that_cannot_be_answered_is_not_kept():
    with TestClient(app) as client:
        tv = display()
        client.put(own(tv), headers=ADMIN, json={"wall": "white"})
        with closing(store.connect()) as connection, connection:
            connection.execute("INSERT INTO art(id, rules, settings, updated_at) VALUES (1, '{}', 'x', 'x')") if not connection.execute("SELECT 1 FROM art").fetchone() else connection.execute("UPDATE art SET settings = 'x'")
        assert null(client, tv).status_code == 503
        with closing(store.connect()) as connection:
            assert connection.execute("SELECT art_settings FROM tvs WHERE id = ?", (tv,)).fetchone()[0] is not None
