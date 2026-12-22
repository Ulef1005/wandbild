"""Re-tagging the vault (#472 slice 2): the run, the cap, stop and resume, the two modes, and the record of the AI's tags.
A fake provider answers; no test reaches the network."""
import json
from contextlib import closing
from datetime import datetime, timedelta, timezone

import pytest

from wandbild import ai, cards, config_store, connections, imports, retag, store, tags
from test_imports import Provider, jpeg

NOW = datetime(2026, 12, 14, 12, 0, tzinfo=timezone(timedelta(hours=1)))


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_STATE", str(tmp_path / "state"))
    monkeypatch.setenv("APP_DB", str(tmp_path / "w.db"))
    monkeypatch.setenv("APP_VAULT", str(tmp_path / "vault"))
    (tmp_path / "state").mkdir()
    store.migrate()
    connections.save_ai("openrouter", "m/one", None)
    config_store.put_secret(connections.AI_KEY, "sk-secret-key")
    return tmp_path


def card_of(card_id):
    return store.vault_cards()[card_id]["card"]


def picture(colour=(200, 30, 30), words=("rain",), also=()):
    """A card made by the import, tagged by a fake provider with `words`."""
    job = imports.begin("upload", now=NOW)
    imports.stage(job, "a.jpg", jpeg(colour))
    done = imports.run(job, transport=Provider(words=list(words), also=list(also), family="ok"), now=NOW)
    return done["items"][0]["card_id"]


def go(card_ids, asked, how="add", provider=None, now=NOW):
    provider = provider or Provider(words=["snow"])
    job = retag.begin(card_ids, asked, how=how, now=now)
    return imports.run(job, transport=provider, now=now), provider, job


def test_add_mode_adds_the_new_tag_keeps_the_rest_and_changes_nothing_else(home):
    card_id = picture()
    before = card_of(card_id)
    done, provider, _ = go([card_id], ["snow", "sea"])
    after = card_of(card_id)
    assert done["state"] == "done" and done["counts"]["done"] == 1
    assert after["words"] == ["rain", "snow"] and after["ai_tags"] == ["rain", "snow"]
    for field in ("title", "kind", "family", "review", "places", "framing", "focus", "file"):
        assert after.get(field) == before.get(field), field
    text = provider.sent[0].decode()
    assert "snow sea" in text and "rain" not in text.split("exactly:")[-1]  # only the asked tags go out


def test_none_fits_leaves_the_card_byte_for_byte_and_is_skipped(home):
    card_id = picture()
    with closing(store.connect()) as connection:
        before = connection.execute("SELECT card, edited_at FROM vault_cards WHERE card_id = ?", (card_id,)).fetchone()
    done, _, _ = go([card_id], ["snow"], provider=Provider(words=["sea"]))  # sea is not among those asked
    assert done["counts"]["skipped"] == 1 and done["counts"]["done"] == 0
    with closing(store.connect()) as connection:
        assert connection.execute("SELECT card, edited_at FROM vault_cards WHERE card_id = ?", (card_id,)).fetchone() == before


def test_replace_mode_takes_off_only_ai_tags_that_were_asked_and_no_longer_fit(home):
    card_id = picture(words=("rain", "sea"))
    with closing(store.connect()) as connection:
        cards.change(card_id, {"words": ["rain", "sea", "snow"]}, connection)  # the owner adds snow by hand
        connection.commit()
    assert card_of(card_id)["ai_tags"] == ["rain", "sea"]
    done, _, _ = go([card_id], ["rain", "snow"], how="replace", provider=Provider(words=["rain"]))
    after = card_of(card_id)
    assert after["words"] == ["rain", "sea", "snow"]  # snow is the owner's: it stays although it was asked and did not fit
    done, _, _ = go([card_id], ["rain", "sea"], how="replace", provider=Provider(words=["rain"]))
    after = card_of(card_id)
    assert after["words"] == ["rain", "snow"] and after["ai_tags"] == ["rain"]  # sea was the AI's, asked and no longer fits


def test_cards_from_before_the_record_count_all_their_tags_as_the_owners(home):
    card_id = picture(words=("rain",))
    with closing(store.connect()) as connection:
        row = connection.execute("SELECT card FROM vault_cards WHERE card_id = ?", (card_id,)).fetchone()
        old = {key: value for key, value in json.loads(row[0]).items() if key != "ai_tags"}
        connection.execute("UPDATE vault_cards SET card = ? WHERE card_id = ?", (json.dumps(old), card_id))
        connection.commit()
    go([card_id], ["rain", "snow"], how="replace", provider=Provider(words=["snow"]))
    after = card_of(card_id)
    assert after["words"] == ["rain", "snow"] and after["ai_tags"] == ["snow"]  # rain stays: nothing is the AI's yet


def test_replace_never_leaves_a_card_without_a_tag_in_words(home):
    card_id = picture(words=("rain",))
    go([card_id], ["rain"], how="replace", provider=Provider(words=[]))
    assert card_of(card_id)["words"] == ["rain"]


def test_a_picture_the_provider_cannot_answer_for_stays_as_it_was_and_is_listed(home):
    good, bad = picture((10, 10, 10)), picture((250, 250, 250))
    calls = []

    class Odd(Provider):
        def __call__(self, url, headers, body):
            calls.append(1)
            if len(calls) == 1:
                return json.dumps({"choices": [{"message": {"content": "no json here"}}], "usage": {"prompt_tokens": 1, "completion_tokens": 1, "cost": 0.01}}).encode()
            return super().__call__(url, headers, body)
    before = card_of(good)
    done, _, _ = go([good, bad], ["snow"], provider=Odd(words=["snow"]))
    states = {item["card_id"]: item["state"] for item in done["items"]}
    assert states[good] == "failed" and states[bad] == "done" and card_of(good) == before


def test_the_cap_pauses_with_the_picture_waiting_and_resume_finishes_without_a_repeated_call(home):
    first, second = picture((10, 10, 10)), picture((250, 250, 250))
    config_store.put_setting(config_store.AI_CAP, "0.03")
    spent = ai.spend("2026-12")
    provider = Provider(cost=0.02, words=["snow"])
    job = retag.begin([first, second], ["snow"], now=NOW)
    paused = imports.run(job, transport=provider, now=NOW)
    assert paused["state"] == "paused" and paused["pause_reason"] == "cap" and len(provider.sent) == 1
    assert [item["state"] for item in paused["items"]] == ["done", "waiting"]
    assert ai.spend("2026-12") == round(spent + 0.02, 6)
    config_store.put_setting(config_store.AI_CAP, "5")
    imports.resume(job, now=NOW)
    done = imports.run(job, transport=provider, now=NOW)
    assert done["state"] == "done" and len(provider.sent) == 2  # the first picture was not asked again


def test_stop_pauses_with_its_own_reason_and_resume_goes_on(home):
    card_id = picture()
    job = retag.begin([card_id], ["snow"], now=NOW)
    assert retag.stop(job, now=NOW)["pause_reason"] == "stopped"
    provider = Provider(words=["snow"])
    assert imports.run(job, transport=provider, now=NOW)["state"] == "paused" and provider.sent == []
    imports.resume(job, now=NOW)
    assert imports.run(job, transport=provider, now=NOW)["state"] == "done" and len(provider.sent) == 1


def test_a_killed_run_resumes_and_a_second_start_waits_for_the_first(home):
    card_id = picture()
    job = retag.begin([card_id], ["snow"], now=NOW)
    with pytest.raises(retag.Busy):
        retag.begin([card_id], ["snow"], now=NOW)
    item = imports.status(job)["items"][0]["id"]
    imports._mark(item, "working", None)  # killed while asking about it
    imports._set(job, "running", None, None, NOW)
    assert imports.run(job, transport=Provider(words=["snow"]), now=NOW)["state"] == "done"
    assert card_of(card_id)["words"] == ["rain", "snow"]
    assert retag.begin([card_id], ["snow"], now=NOW)  # the first is over


def test_a_bad_list_is_refused_and_a_re_tag_is_not_in_the_recent_imports(home):
    card_id = picture()
    for ids, asked in (([], ["snow"]), ([card_id], []), ([card_id], ["no-such-tag"]), (["nope"], ["snow"])):
        with pytest.raises(imports.Refused):
            retag.begin(ids, asked, now=NOW)
    go([card_id], ["snow"])
    assert all(job["source"] != "retag" for job in imports.recent())


def test_the_marker_moves_when_the_run_finishes(home):
    card_id = picture()
    job = retag.begin([card_id], ["snow"], marker=41, now=NOW)
    assert config_store.get(config_store.RETAG_LAST) is None
    imports.run(job, transport=Provider(words=["snow"]), now=NOW)
    assert json.loads(config_store.get(config_store.RETAG_LAST))["tag_id"] == 41


def test_a_tag_added_or_removed_by_hand_and_a_rename_keep_the_record_right(home):
    card_id = picture(words=("rain", "snow"))
    assert card_of(card_id)["ai_tags"] == ["rain", "snow"]
    with closing(store.connect()) as connection:
        cards.change(card_id, {"words": ["rain", "snow", "sea"]}, connection)  # sea added by hand
        connection.commit()
    assert card_of(card_id)["ai_tags"] == ["rain", "snow"]
    with closing(store.connect()) as connection:
        cards.edit([card_id], {"remove_tags": ["snow"]}, connection)
        connection.commit()
    assert card_of(card_id)["ai_tags"] == ["rain"]
    found = next(tag for group in tags.listing() for tag in group["tags"] if tag["name"] == "rain")
    tags.change_tag(found["id"], {"name": "drizzle"})
    assert card_of(card_id)["words"][0] == "drizzle" and card_of(card_id)["ai_tags"] == ["drizzle"]


def test_a_stop_is_never_overwritten_by_a_later_transition(home):
    card_id = picture()
    job = retag.begin([card_id], ["snow"], now=NOW)
    retag.stop(job, now=NOW)
    assert retag._to(job, "paused", "cap", None, NOW) is False
    assert imports.status(job)["pause_reason"] == "stopped"
    assert retag._to(job, "done", None, None, NOW) is False


def test_a_damaged_question_file_fails_the_pictures_and_does_not_crash(home):
    card_id = picture()
    job = retag.begin([card_id], ["snow"], now=NOW)
    (imports._home(job) / retag.PARAMS).write_text('{"tags": [1], "mode": "add"}')
    done = imports.run(job, transport=Provider(words=["snow"]), now=NOW)
    assert done["items"][0]["state"] == "failed" and card_of(card_id)["words"] == ["rain"]


def test_a_failed_queue_leaves_no_ghost_job(home, monkeypatch):
    card_id = picture()

    def boom(*args, **kwargs):
        raise RuntimeError("disk full")
    with monkeypatch.context() as patched:
        patched.setattr(imports, "queue", boom)
        with pytest.raises(RuntimeError):
            retag.begin([card_id], ["snow"], now=NOW)
    assert retag.unfinished() is None and retag.begin([card_id], ["snow"], now=NOW)


def test_removing_and_merging_tags_keep_the_record_right(home):
    card_id = picture(words=("rain", "snow"))
    snow = next(t for g in tags.listing() for t in g["tags"] if t["name"] == "snow")
    tags.remove_tag(snow["id"], confirm=True)
    assert card_of(card_id)["ai_tags"] == ["rain"]


def test_a_folder_card_is_re_tagged_and_then_the_folder_import_leaves_it_alone(home):
    from wandbild import vault
    folder = home / "vault"
    (folder / "pictures").mkdir(parents=True)
    (folder / "pictures" / "rain.jpg").write_bytes(jpeg((30, 90, 200)))
    entry = {"id": "f1", "title": "Folder rain", "words": ["rain"], "also": [], "family": "ok", "places": "w", "focus": [0.5, 0.5],
             "trim": [0, 0, 0, 0], "file": "rain.jpg", "private": False, "w": 60, "h": 40}
    (folder / "cards.json").write_text(json.dumps({"list": vault.word_list(), "cards": [entry]}))
    assert vault.import_(folder, now=NOW)["added"] == 1
    before = card_of("f1")
    done, provider, _ = go(["f1"], ["snow"])
    after = card_of("f1")
    assert done["state"] == "done" and len(provider.sent) == 1
    assert after["words"] == ["rain", "snow"] and after["ai_tags"] == ["snow"]
    assert all(after[field] == before[field] for field in ("title", "family", "places", "file", "focus"))
    assert store.vault_cards()["f1"]["edited_at"]  # an edited card is the app's: the folder import keeps it
    assert vault.import_(folder, now=NOW)["kept"] == 1 and card_of("f1")["words"] == ["rain", "snow"]
