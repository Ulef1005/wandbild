"""Display validation, transactional secret storage, and clearing optional values."""
import pytest

from wandbild import kit, walls


def _stub_kind(monkeypatch):
    stub = kit.AddOn(
        kind="display",
        id="stub",
        name="Stub",
        about="",
        settings=(
            kit.number("size", "Size", default=1),
            kit.text("note", "Note", required=False),
            kit.secret("api_key", "API key", required=False),
        ),
        make=lambda *a, **k: None,
        file=__file__,
    )
    monkeypatch.setattr(walls, "_kind", lambda number: stub)
    return stub


@pytest.mark.parametrize("bad", [float("inf"), float("-inf"), float("nan"), True, pytest.param(10**400, id="huge-int")])
def test_put_rejects_non_finite_or_bool_number_setting(home, monkeypatch, bad):
    _stub_kind(monkeypatch)
    with pytest.raises(walls.Wrong, match="wrong type"):
        walls.put({"kind": "stub", "name": "Hall", "settings": {"size": bad}})


def test_put_saves_finite_number_setting(home, monkeypatch):
    _stub_kind(monkeypatch)
    number = walls.put({"kind": "stub", "name": "Hall", "settings": {"size": 2.5}})
    assert walls.get(number)["settings"]["size"] == 2.5


def test_put_rejects_null_for_required_setting(home, monkeypatch):
    _stub_kind(monkeypatch)
    number = walls.put({"kind": "stub", "name": "Hall", "settings": {"size": 5}})
    with pytest.raises(walls.Wrong, match="Size is required"):
        walls.put({"settings": {"size": None}}, number)
    assert walls.get(number)["settings"]["size"] == 5


def test_secret_put_failure_rolls_back_display_row(home, monkeypatch):
    _stub_kind(monkeypatch)
    real_put = walls.secrets.put

    def fail_after_write(name, value, c=None):
        real_put(name, value, c)
        raise RuntimeError("secret failed")

    monkeypatch.setattr(walls.secrets, "put", fail_after_write)
    with pytest.raises(RuntimeError, match="secret failed"):
        walls.put({"kind": "stub", "name": "Hall", "settings": {"size": 5, "api_key": "s3cr3t"}})
    assert walls.every() == []
    assert walls.secrets.names("display.") == set()


def test_null_clears_optional_setting_and_secret(home, monkeypatch):
    _stub_kind(monkeypatch)
    number = walls.put({"kind": "stub", "name": "Hall", "settings": {"size": 5, "note": "west", "api_key": "s3cr3t"}})
    saved = walls.get(number)
    assert saved["settings"]["note"] == "west" and saved["secrets"] == ["api_key"]
    walls.put({"settings": {"note": None, "api_key": None}}, number)
    updated = walls.get(number)
    assert "note" not in updated["settings"]
    assert updated["secrets"] == []
