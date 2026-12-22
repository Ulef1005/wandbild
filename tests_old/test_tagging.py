"""The tagging call of the art import (#18 slice 2, #281): what leaves the house, what comes back and what it costs."""
import json

import pytest
from PIL import Image

from wandbild import config_store, connections, store, tagging
from wandbild.plugins import http

WORDS = ["rain", "snow", "sea"]


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_STATE", str(tmp_path / "state"))
    monkeypatch.setenv("APP_DB", str(tmp_path / "w.db"))
    (tmp_path / "state").mkdir()
    store.migrate()
    return tmp_path


def connect(provider="openrouter", model="m/one", base=None, key="sk-secret-key", price=None):
    connections.save_ai(provider, model, base)
    if key:
        config_store.put_secret(connections.AI_KEY, key)
    if price:
        config_store.put_setting(config_store.AI_PRICE_IN, str(price[0]))
        config_store.put_setting(config_store.AI_PRICE_OUT, str(price[1]))
    return tagging.config()


def exif_jpeg(path):
    image = Image.new("RGB", (3000, 2000), (20, 90, 160))
    exif = Image.Exif()
    exif[0x010E] = "SECRET-DESCRIPTION-IN-EXIF"
    exif[0x013B] = "SECRET-ARTIST-IN-EXIF"
    image.save(path, "JPEG", exif=exif.tobytes())
    return path.read_bytes()


def reply(**fields):
    return json.dumps({"words": ["rain"], "family": "ok", **fields})


def chat(text, usage=None):
    return json.dumps({"choices": [{"message": {"content": text}}], "usage": usage or {}}).encode()


def test_the_copy_that_leaves_is_small_and_carries_no_exif(home):
    data = exif_jpeg(home / "Holiday in Linz.jpg")
    assert b"SECRET-DESCRIPTION-IN-EXIF" in data
    copy = tagging.copy_for_provider(data)
    assert b"SECRET" not in copy and b"Exif" not in copy
    import io
    with Image.open(io.BytesIO(copy)) as shown:
        assert max(shown.size) == 1024 and shown.format == "JPEG" and not shown.getexif()


@pytest.mark.parametrize("provider,base", [("openrouter", None), ("anthropic", None), ("on-device", "http://127.0.0.1:11434")])
def test_the_request_holds_the_copy_the_prompt_and_the_words_and_nothing_else(home, provider, base):
    cfg = connect(provider, "m1", base, key=None if provider == "on-device" else "sk-secret-key", price=(3, 15))
    seen = []
    answers = {"anthropic": json.dumps({"content": [{"type": "text", "text": reply()}], "usage": {"input_tokens": 10, "output_tokens": 5}}).encode()}

    def transport(url, headers, body):
        seen.append((url, headers, body))
        return answers.get(provider) or chat(reply(), {"prompt_tokens": 10, "completion_tokens": 5, "cost": 0.004})
    data = exif_jpeg(home / "Holiday in Linz.jpg")
    tagging.propose(data, cfg, WORDS, transport=transport, record=lambda usage: None)
    url, headers, body = seen[0]
    text = body.decode()
    assert url.endswith("/v1/messages" if provider == "anthropic" else "/v1/chat/completions")
    for secret in ("Holiday", "Linz", "SECRET", ".jpg", "sk-secret-key"):
        assert secret not in text
    assert "rain snow sea" in text and "family" in text
    assert ("x-api-key" in headers) == (provider == "anthropic") and ("Authorization" in headers) == (provider == "openrouter")


def test_the_reply_is_cut_to_what_a_card_may_hold(home):
    text = json.dumps({"words": ["rain", "not-a-tag", "rain", "snow"], "also": ["snow", "sea", 5], "kind": "wallpaper",
                       "title": "  A   very\x00 long  ", "artist": 7, "year": 1999, "utility": "yes", "family": "maybe",
                       "focus": [2, "x"], "framing": {"mode": "stretch", "zoom": 9, "mat": -1}, "id": "evil", "file": "../x"})
    found = tagging.sanitize(text, set(WORDS))
    assert found["words"] == ["rain", "snow"] and found["also"] == ["sea"] and "kind" not in found
    assert "title" not in found and "artist" not in found and found["year"] == "1999" and "utility" not in found
    assert found["family"] == "ask" and found["focus"] == [1.0, 0.5]
    assert found["framing_proposal"] == {"mode": "fit", "zoom": 1.5, "mat": 0.0}
    assert "id" not in found and "file" not in found


def test_a_reply_without_a_usable_tag_or_without_json_is_a_bad_answer(home):
    for text in ("no json here", '{"words": ["unknown"]}', '{"words": "rain"}', "[1, 2]"):
        with pytest.raises(tagging.BadAnswer):
            tagging.sanitize(text, set(WORDS))
    assert tagging.sanitize('Sure! ```json\n{"words": ["sea"]}\n```', set(WORDS))["words"] == ["sea"]


def test_the_cost_is_the_providers_own_else_tokens_times_the_prices_else_the_job_does_not_start(home):
    assert tagging.cost_of({"provider": "openrouter", "price_in": None, "price_out": None}, 10, 5, 0.004) == 0.004
    assert tagging.cost_of({"provider": "on-device", "price_in": None, "price_out": None}, 10, 5, None) == 0
    cfg = {"provider": "anthropic", "price_in": 3.0, "price_out": 15.0}
    assert tagging.cost_of(cfg, 1_000_000, 100_000, None) == 4.5
    with pytest.raises(tagging.Unpriced):
        tagging.cost_of({"provider": "anthropic", "price_in": None, "price_out": 1.0}, 1, 1, None)
    assert tagging.priced(connect("openrouter")) and not tagging.priced(connect("anthropic", "m2"))
    assert tagging.priced(connect("anthropic", "m2", price=(3, 15)))


def test_a_call_that_was_answered_is_counted_before_its_text_is_read(home):
    cfg = connect()
    counted = []
    with pytest.raises(tagging.BadAnswer):
        tagging.propose(exif_jpeg(home / "a.jpg"), cfg, WORDS, transport=lambda *a: chat("rubbish", {"prompt_tokens": 7, "completion_tokens": 3, "cost": 0.01}),
                        record=counted.append)
    assert counted == [{"tokens_in": 7, "tokens_out": 3, "cost": 0.01}]


@pytest.mark.parametrize("failure,wanted", [(http.NotAllowed("x"), tagging.KeyRefused), (http.Offline("x"), tagging.Transient),
                                            (http.RateLimited("x"), tagging.Transient), (http.ServerError("x"), tagging.Transient),
                                            (http.HTTPFailed("x"), tagging.BadAnswer)])
def test_the_providers_failures_have_their_own_kinds(home, failure, wanted):
    cfg = connect()

    def transport(*_):
        raise failure
    with pytest.raises(wanted):
        tagging.propose(exif_jpeg(home / "a.jpg"), cfg, WORDS, transport=transport)


def test_no_connection_or_no_key_is_said_before_anything_is_sent(home):
    with pytest.raises(tagging.Unpriced):
        tagging.config()
    connections.save_ai("openrouter", "m/one", None)
    with pytest.raises(tagging.KeyRefused):
        tagging.config()


@pytest.mark.parametrize("provider,base", [("openrouter", None), ("anthropic", None), ("on-device", "http://127.0.0.1:11434")])
def test_a_retag_request_asks_only_for_tags_and_sends_the_same_small_copy_without_names(home, provider, base):
    import base64
    import io
    cfg = connect(provider, "m1", base, key=None if provider == "on-device" else "sk-secret-key", price=(3, 15))
    seen = []
    answers = {"anthropic": json.dumps({"content": [{"type": "text", "text": '{"words": []}'}], "usage": {"input_tokens": 10, "output_tokens": 5}}).encode()}

    def transport(url, headers, body):
        seen.append(body)
        return answers.get(provider) or chat('{"words": []}', {"prompt_tokens": 10, "completion_tokens": 5, "cost": 0.004})
    data = exif_jpeg(home / "Holiday in Linz.jpg")
    found = tagging.propose(data, cfg, ["snow"], transport=transport, record=lambda usage: None, retag=True)
    assert found == {"words": [], "also": []}  # "none fits" is an answer, not an error
    text = seen[0].decode()
    for secret in ("Holiday", "Linz", "SECRET", ".jpg", "sk-secret-key", '\"family\"', '\"title\"', '\"framing\"', '\"focus\"'):
        assert secret not in text
    assert "snow" in text
    body = json.loads(text)
    content = body["messages"][0]["content"]
    image = next(part for part in content if part["type"] in ("image", "image_url"))
    encoded = image["source"]["data"] if image["type"] == "image" else image["image_url"]["url"].split(",", 1)[1]
    with Image.open(io.BytesIO(base64.b64decode(encoded))) as shown:
        assert shown.format == "JPEG" and max(shown.size) <= 1024 and not shown.getexif()


def test_a_retag_reply_holds_only_words_and_also_and_may_be_empty(home):
    text = json.dumps({"words": ["rain", "nope"], "also": ["rain", "sea"], "family": "ok", "title": "T", "kind": "poster"})
    assert tagging.sanitize(text, set(WORDS), retag=True) == {"words": ["rain"], "also": ["sea"]}
    assert tagging.sanitize('{"words": ["unknown"]}', set(WORDS), retag=True) == {"words": [], "also": []}
    assert tagging.sanitize('{}', set(WORDS), retag=True) == {"words": [], "also": []}
    for text in ("no json here", "[1, 2]"):
        with pytest.raises(tagging.BadAnswer):
            tagging.sanitize(text, set(WORDS), retag=True)


def test_a_retag_reply_keeps_every_tag_that_fits_and_refuses_a_wrong_type(home):
    many = [f"t{n}" for n in range(12)]
    found = tagging.sanitize(json.dumps({"words": many, "also": many}), set(many), retag=True)
    assert found["words"] == many and found["also"] == []  # no cap of 8 on words: the prompt asks for every tag that fits
    for text in ('{"words": "rain"}', '{"words": {"rain": true}}', '{"words": [], "also": "sea"}'):
        with pytest.raises(tagging.BadAnswer):
            tagging.sanitize(text, set(WORDS), retag=True)
