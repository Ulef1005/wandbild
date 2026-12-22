"""The art import job (#18 slice 2, #281): staging, the call per picture, the cap, a refused key, resuming, the second root."""
import io
import json
import zipfile
from contextlib import closing
from datetime import datetime, timedelta, timezone

import pytest
from PIL import Image

from wandbild import ai, cards, config_store, connections, imports, store, thumb, vault

NOW = datetime(2026, 12, 14, 12, 0, tzinfo=timezone(timedelta(hours=1)))


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_STATE", str(tmp_path / "state"))
    monkeypatch.setenv("APP_DB", str(tmp_path / "w.db"))
    (tmp_path / "state").mkdir()
    store.migrate()
    connections.save_ai("openrouter", "m/one", None)
    config_store.put_secret(connections.AI_KEY, "sk-secret-key")
    return tmp_path


def jpeg(colour=(200, 30, 30), size=(60, 40)):
    out = io.BytesIO()
    Image.new("RGB", size, colour).save(out, "JPEG")
    return out.getvalue()


class Provider:
    """A stand-in for the network: counts calls, keeps what was sent, answers with a cost."""

    def __init__(self, cost=0.01, family="ask", fail=None, words=None, also=None):
        self.cost, self.family, self.fail, self.sent = cost, family, fail, []
        self.words, self.also = words or ["rain"], also or []

    def __call__(self, url, headers, body):
        self.sent.append(body)
        if self.fail:
            raise self.fail
        text = json.dumps({"words": self.words, "also": self.also, "title": "Rainy Linz", "family": self.family, "kind": "photo"})
        return json.dumps({"choices": [{"message": {"content": text}}],
                           "usage": {"prompt_tokens": 100, "completion_tokens": 20, "cost": self.cost}}).encode()


def start(*pictures):
    job = imports.begin("upload", now=NOW)
    for name, data in pictures:
        imports.stage(job, name, data)
    return job


def test_a_picture_becomes_a_card_with_the_tagging_and_the_usage_is_counted(home):
    job = start(("Holiday in Linz.jpg", jpeg()))
    provider = Provider(cost=0.012, family="ok")
    done = imports.run(job, transport=provider, now=NOW)
    assert done["state"] == "done" and done["counts"]["done"] == 1 and len(provider.sent) == 1
    card_id = done["items"][0]["card_id"]
    row = store.vault_cards()[card_id]
    assert row["origin"] == "app" and row["card"]["words"] == ["rain"] and row["card"]["kind"] == "photo"
    assert row["card"]["title"] == "Rainy Linz"  # the provider's title; the file's name only when it gave none
    assert row["card"]["family"] == "ok" and row["card"].get("review") == "done"
    assert row["card"]["ai_tags"] == ["rain"]  # the tags the AI set, so a re-tag can tell them from the owner's (#472)
    assert ai.spend("2026-12") == 0.012
    assert not (store.state_dir() / "imports" / str(job)).exists()


def test_nothing_that_names_or_describes_the_file_reaches_the_provider(home):
    exif = Image.Exif()
    exif[0x010E] = "SECRET-IN-EXIF"
    out = io.BytesIO()
    Image.new("RGB", (60, 40), (1, 2, 3)).save(out, "JPEG", exif=exif.tobytes())
    job = start(("Holiday in Linz.jpg", out.getvalue()))
    provider = Provider()
    imports.run(job, transport=provider, now=NOW)
    sent = provider.sent[0].decode()
    assert "Holiday" not in sent and "Linz" not in sent and "SECRET" not in sent and "sk-secret-key" not in sent


def test_an_ask_card_never_reaches_pick_and_an_ok_card_does(home):
    imports.run(start(("a.jpg", jpeg((200, 0, 0)))), transport=Provider(family="ask"), now=NOW)
    assert vault.pick("rain", "w", "b1", NOW.date(), remember=False) is None
    imports.run(start(("b.jpg", jpeg((0, 0, 200)))), transport=Provider(family="ok"), now=NOW)
    found = vault.pick("rain", "w", "b1", NOW.date(), remember=False)
    assert found is not None and found["sha256"] == next(r["sha256"] for r in store.vault_cards().values() if r["card"]["family"] == "ok")


def test_a_picture_the_vault_has_is_skipped_without_a_call(home):
    data = jpeg()
    imports.run(start(("a.jpg", data)), transport=Provider(), now=NOW)
    provider = Provider()
    again = imports.run(start(("copy of a.jpg", data)), transport=provider, now=NOW)
    assert again["counts"]["skipped"] == 1 and provider.sent == [] and len(store.vault_cards()) == 1


def test_the_job_pauses_before_the_call_that_would_pass_the_cap_and_goes_on_when_raised(home):
    config_store.put_setting(config_store.AI_CAP, "0.05")
    ai.record(NOW, 1, 1, 0.045)  # 0.045 spent; the estimate is 0.045 (one row): 0.09 > 0.05
    job = start(("a.jpg", jpeg((1, 1, 1))), ("b.jpg", jpeg((2, 2, 2))))
    provider = Provider()
    paused = imports.run(job, transport=provider, now=NOW)
    assert paused["state"] == "paused" and paused["pause_reason"] == "cap" and provider.sent == []
    assert paused["counts"]["waiting"] == 2
    config_store.put_setting(config_store.AI_CAP, "5")
    done = imports.run(job, transport=provider, now=NOW)
    assert done["state"] == "done" and done["counts"]["done"] == 2 and len(provider.sent) == 2


def test_the_cap_counts_the_months_spend_in_house_time(home):
    ai.record(datetime(2026, 11, 30, 12, tzinfo=timezone.utc), 1, 1, 4.9)  # last month's spend does not count against December
    done = imports.run(start(("a.jpg", jpeg())), transport=Provider(), now=NOW)
    assert done["state"] == "done"


def test_a_refused_key_pauses_the_import_and_the_picture_waits(home):
    from wandbild.plugins import http
    job = start(("a.jpg", jpeg()))
    paused = imports.run(job, transport=Provider(fail=http.NotAllowed("401")), now=NOW)
    assert paused["state"] == "paused" and paused["pause_reason"] == "key" and paused["counts"]["waiting"] == 1
    assert store.vault_cards() == {}
    done = imports.run(job, transport=Provider(), now=NOW)
    assert done["state"] == "done" and done["counts"]["done"] == 1


def test_no_answer_pauses_for_the_provider_and_an_unreadable_answer_fails_one_picture(home):
    from wandbild.plugins import http
    job = start(("a.jpg", jpeg((5, 5, 5))), ("b.jpg", jpeg((6, 6, 6))))
    assert imports.run(job, transport=Provider(fail=http.Offline("x")), now=NOW)["pause_reason"] == "provider"

    class Rubbish(Provider):
        def __call__(self, url, headers, body):
            self.sent.append(body)
            return json.dumps({"choices": [{"message": {"content": "no json"}}], "usage": {"cost": 0.01}}).encode()
    done = imports.run(job, transport=Rubbish(), now=NOW)
    assert done["state"] == "done" and done["counts"]["failed"] == 2
    assert "description" in done["items"][0]["error"] or "usable" in done["items"][0]["error"]
    assert ai.spend("2026-12") == 0.02  # both calls cost money


def test_an_unpriced_provider_does_not_start(home):
    connections.save_ai("anthropic", "claude-x", None)
    job = start(("a.jpg", jpeg()))
    paused = imports.run(job, transport=Provider(), now=NOW)
    assert paused["state"] == "paused" and paused["pause_reason"] == "no_price" and paused["counts"]["waiting"] == 1


def test_no_connection_pauses_with_not_set(home):
    with closing(store.connect()) as connection, connection:
        connection.execute("DELETE FROM settings WHERE key = ?", (connections.AI_PROVIDER,))
    assert imports.run(start(("a.jpg", jpeg())), transport=Provider(), now=NOW)["pause_reason"] == "not_set"


def test_a_killed_job_resumes_and_a_card_it_had_already_added_is_done_not_skipped(home):
    data = jpeg((9, 9, 9))
    job = start(("a.jpg", data), ("b.jpg", jpeg((8, 8, 8))))
    imports.add_picture(next((store.state_dir() / "imports" / str(job)).glob("1.*")), {"words": ["rain"]})  # added, then killed
    with closing(store.connect()) as connection, connection:
        connection.execute("UPDATE import_items SET state = 'working' WHERE id = 1")
        connection.execute("UPDATE imports SET state = 'running' WHERE id = ?", (job,))
    provider = Provider()
    done = imports.run(job, transport=provider, now=NOW)
    assert [i["state"] for i in done["items"]] == ["done", "done"] and done["items"][0]["card_id"] and len(provider.sent) == 1


def test_a_zip_is_unpacked_by_content_with_its_limits(home, monkeypatch):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        archive.writestr("../../evil.jpg", jpeg((1, 2, 3)))
        archive.writestr("sub/ok.png", b"not a picture")
        archive.writestr("notes.txt", "hello")
        archive.writestr("__MACOSX/._x.jpg", b"x")
        archive.writestr("dir/", "")
    job = imports.begin("zip", now=NOW)
    ids = imports.stage(job, "art.zip", out.getvalue())
    listing = imports.status(job)["items"]
    assert len(ids) == 2 and [i["name"] for i in listing] == ["evil.jpg", "ok.png"] and listing[1]["state"] == "failed"
    place = store.state_dir() / "imports" / str(job)
    assert sorted(p.name for p in place.iterdir()) == [f"{ids[0]}.jpg"] and not (store.state_dir().parent / "evil.jpg").exists()
    monkeypatch.setattr(imports, "MAX_ENTRIES", 1)
    with pytest.raises(imports.Refused, match="more than"):
        imports.stage(imports.begin("zip"), "art.zip", out.getvalue())
    with pytest.raises(imports.Refused):
        imports.stage(imports.begin("zip"), "bad.zip", b"PK\x03\x04garbage")


def test_a_picture_of_the_app_is_found_in_its_own_root_by_the_vault_the_thumbnail_and_the_delete(home):
    done = imports.run(start(("a.jpg", jpeg())), transport=Provider(family="ok"), now=NOW)
    card_id = done["items"][0]["card_id"]
    row = store.vault_cards()[card_id]
    assert vault._usable(row, vault.vault_folder()) == imports.vault_pictures() / row["card"]["file"]
    assert thumb.for_card(card_id).is_file()
    from fastapi.testclient import TestClient
    from wandbild.app import app
    with TestClient(app) as client:
        answer = client.delete(f"/api/v1/pictures/{card_id}", headers={"Authorization": "Bearer test-token"})
    assert answer.status_code == 200 and answer.json()["file_removed"] is True
    assert not (imports.vault_pictures() / row["card"]["file"]).exists()


def test_editing_a_folder_card_leaves_its_origin_and_its_folder_root(home):
    with closing(store.connect()) as connection, connection:
        pass
    whole = {"id": "f1", "title": "T", "words": ["rain"], "also": [], "family": "ok", "places": "w", "focus": [0.5, 0.5],
             "trim": [0, 0, 0, 0], "file": "f1.jpg", "private": False, "w": 8, "h": 6}
    data = jpeg()
    import hashlib
    store.save_vault_cards([("f1", whole, hashlib.sha256(data).hexdigest(), NOW.isoformat(), None)])
    with closing(store.connect()) as connection:
        cards.change("f1", {"title": "Edited"}, connection)
        connection.commit()
    row = store.vault_cards()["f1"]
    assert row["origin"] == "folder" and row["edited_at"]
    folder = home / "folder"
    (folder / "pictures").mkdir(parents=True)
    (folder / "pictures" / "f1.jpg").write_bytes(data)
    row["card"]["file"] = "f1.jpg"
    assert vault._usable(row, folder) is not None  # the folder's file, not the app's root


def test_a_picture_the_provider_gave_no_title_takes_the_name_it_came_with(home):
    class Untitled(Provider):
        def __call__(self, url, headers, body):
            self.sent.append(body)
            return json.dumps({"choices": [{"message": {"content": json.dumps({"words": ["rain"]})}}], "usage": {"cost": 0.01}}).encode()
    done = imports.run(start(("Holiday in Linz.jpg", jpeg())), transport=Untitled(), now=NOW)
    assert store.vault_cards()[done["items"][0]["card_id"]]["card"]["title"] == "Holiday in Linz"
    assert imports._title("a\nb\x00.jpg") == "Untitled"


def test_an_import_with_nothing_to_ask_finishes_without_an_ai_connection(home):
    with closing(store.connect()) as connection, connection:
        connection.execute("DELETE FROM settings WHERE key = ?", (connections.AI_PROVIDER,))
    job = start(("notes.txt", b"hello"))
    done = imports.run(job, transport=Provider(), now=NOW)
    assert done["state"] == "done" and done["counts"]["failed"] == 1


def test_a_provider_that_reports_no_cost_is_counted_at_the_estimate_and_hostile_numbers_fail_one_picture(home):
    class NoCost(Provider):
        def __call__(self, url, headers, body):
            self.sent.append(body)
            return json.dumps({"choices": [{"message": {"content": json.dumps({"words": ["rain"], "family": "ok"})}}],
                               "usage": {"prompt_tokens": 5, "completion_tokens": 5}}).encode()
    done = imports.run(start(("a.jpg", jpeg((3, 3, 3)))), transport=NoCost(), now=NOW)
    assert done["state"] == "done" and ai.spend("2026-12") == ai.FLOOR

    class Hostile(Provider):
        def __call__(self, url, headers, body):
            self.sent.append(body)
            text = '{"words": ["rain"], "focus": [1' + "0" * 400 + ', 1' + "0" * 400 + ']}'
            return json.dumps({"choices": [{"message": {"content": text}}], "usage": {"cost": 1e999, "prompt_tokens": 10 ** 30}}).encode()
    again = imports.run(start(("b.jpg", jpeg((4, 4, 4)))), transport=Hostile(), now=NOW)
    assert again["state"] == "done" and again["counts"]["done"] == 1 and store.vault_cards()


def test_staging_into_a_running_or_missing_import_is_refused(home):
    job = imports.begin("upload", now=NOW)
    with closing(store.connect()) as connection, connection:
        connection.execute("UPDATE imports SET state = 'running' WHERE id = ?", (job,))
    with pytest.raises(imports.Refused):
        imports.stage(job, "a.jpg", jpeg())
    with pytest.raises(imports.Refused):
        imports.stage(999, "a.jpg", jpeg())
    empty = imports.begin("zip")
    assert imports.stage(empty, "e.zip", b"PK\x05\x06" + b"\x00" * 18) == []


def test_a_duplicate_of_an_older_picture_is_skipped_also_after_a_kill(home):
    data = jpeg((7, 7, 7))
    imports.add_picture(_file(home, "old.jpg", data), {"words": ["rain"]}, now=NOW - timedelta(days=3))
    job = start(("new.jpg", data))
    with closing(store.connect()) as connection, connection:
        connection.execute("UPDATE import_items SET state = 'working' WHERE import_id = ?", (job,))
    done = imports.run(job, transport=Provider(), now=NOW)
    assert done["counts"]["skipped"] == 1 and done["counts"]["done"] == 0


def _file(home, name, data):
    target = home / name
    target.write_bytes(data)
    return target


def test_a_kind_on_the_import_reaches_every_card_and_beats_the_proposal(home):
    job = imports.begin("upload", now=NOW)
    imports.set_kind(job, "poster")
    imports.stage(job, "a.jpg", jpeg((10, 20, 30)))
    imports.stage(job, "b.jpg", jpeg((30, 20, 10)))
    done = imports.run(job, transport=Provider(family="ok"), now=NOW)
    kinds = [store.vault_cards()[item["card_id"]]["card"]["kind"] for item in done["items"]]
    assert kinds == ["poster", "poster"]  # the provider said photo


def test_without_a_kind_the_tagger_proposes_and_a_bad_kind_is_refused(home):
    job = start(("a.jpg", jpeg()))
    done = imports.run(job, transport=Provider(), now=NOW)
    assert store.vault_cards()[done["items"][0]["card_id"]]["card"]["kind"] == "photo"
    with pytest.raises(imports.Refused):
        imports.set_kind(job, "painting")


def test_the_kind_is_kept_with_the_import_until_it_is_done(home):
    job = imports.begin("upload", now=NOW)
    imports.set_kind(job, "drawing")
    imports.stage(job, "a.jpg", jpeg())
    assert imports._kind(job, None) == "drawing"  # a restart reads it again from the import's folder
    imports.run(job, transport=Provider(), now=NOW)
    assert imports._kind(job, None) is None and not (store.state_dir() / "imports" / str(job)).exists()


def test_the_result_counts_match_the_cards_the_import_made(home):
    job = start(("a.jpg", jpeg((1, 2, 3))), ("b.jpg", jpeg((3, 2, 1))), ("c.jpg", jpeg((9, 9, 9))))
    done = imports.run(job, transport=Provider(family="ask"), now=NOW)
    assert done["counts"]["done"] == 3 and done["with_mat"] == 3 and done["to_review"] == 3
    again = start(("d.jpg", jpeg((5, 5, 5))))
    assert imports.run(again, transport=Provider(family="ok"), now=NOW)["to_review"] == 0
    assert imports.status(again)["with_mat"] == 1


def test_a_drawing_goes_to_art_review_even_when_it_is_family_friendly(home):
    job = imports.begin("upload", now=NOW)
    imports.set_kind(job, "drawing")
    imports.stage(job, "a.jpg", jpeg())
    done = imports.run(job, transport=Provider(family="ok"), now=NOW)
    assert store.vault_cards()[done["items"][0]["card_id"]]["card"]["review"] == "needs" and done["to_review"] == 1


def test_a_retired_card_is_not_counted_and_a_damaged_kind_file_falls_back_to_the_tagger(home):
    job = start(("a.jpg", jpeg((1, 1, 1))), ("b.jpg", jpeg((2, 2, 2))))
    (store.state_dir() / "imports" / str(job) / "kind").write_bytes(b"\xff\xfe")
    done = imports.run(job, transport=Provider(), now=NOW)
    assert done["state"] == "done" and done["to_review"] == 2
    retired = done["items"][0]["card_id"]
    with closing(store.connect()) as connection, connection:
        connection.execute("UPDATE vault_cards SET retired_at = ? WHERE card_id = ?", (NOW.isoformat(), retired))
    after = imports.status(job)
    assert after["to_review"] == 1 and after["with_mat"] == 1


def test_card_fields_staged_beside_a_picture_pre_fill_its_card_and_the_caller_kind_still_wins(home):
    job = imports.begin("commons", now=NOW, staging=True)
    fields = {"title": "The Wave", "artist": "Hokusai", "source": {"site": "commons", "id": "File:Wave.jpg", "url": "https://example.org/w"},
              "licence": {"code": "pd", "name": "Public domain", "url": ""}, "credit": "Hokusai, via Wikimedia Commons", "private": False}
    imports.stage_with_fields(job, "The Wave", jpeg(), fields)
    imports.queue(job, now=NOW)
    done = imports.run(job, transport=Provider(family="ok"), now=NOW)
    card = store.vault_cards()[done["items"][0]["card_id"]]["card"]
    assert card["title"] == "The Wave" and card["artist"] == "Hokusai" and card["source"]["site"] == "commons"
    assert card["credit"] == "Hokusai, via Wikimedia Commons" and card["words"] == ["rain"]


def test_staging_card_fields_that_a_caller_may_not_set_is_refused_and_a_damaged_file_is_ignored(home):
    job = imports.begin("commons", now=NOW, staging=True)
    with pytest.raises(imports.Refused):
        imports.stage_with_fields(job, "x", jpeg(), {"file": "../../etc/passwd"})
    item = imports.stage_with_fields(job, "x", jpeg(), {"title": "Fine"})[0]
    place = imports._home(job)
    (place / f"{item}{imports.FIELDS}").write_text("[not an object", encoding="utf-8")
    assert imports._fields(place, item) == {}


def test_ai_tags_hold_words_and_also_and_are_left_out_when_the_caller_gave_tags(home):
    job = start(("a.jpg", jpeg((10, 20, 30))))
    done = imports.run(job, transport=Provider(words=["rain"], also=["snow"]), now=NOW)
    assert store.vault_cards()[done["items"][0]["card_id"]]["card"]["ai_tags"] == ["rain", "snow"]
    job = imports.begin("commons", now=NOW, staging=True)
    imports.stage_with_fields(job, "b", jpeg((30, 20, 10)), {"words": ["snow"]})
    imports.queue(job, now=NOW)
    done = imports.run(job, transport=Provider(), now=NOW)
    card = store.vault_cards()[done["items"][0]["card_id"]]["card"]
    assert card["words"] == ["snow"] and "ai_tags" not in card  # the caller's tags are not the AI's
