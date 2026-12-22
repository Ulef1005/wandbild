"""Several pictures on one wall: which belong together, how a layout is read, and that every rule still counts."""
from datetime import datetime, timedelta

import pytest

from pictures import jpeg
from wandbild import collage, db, engine, kit, library, plan, render
from wandbild.tv import TvState
from test_engine import NOON, tv  # noqa: F401 - the fixture

UPRIGHT, WIDE = (420, 600), (600, 400)


def add(number, *tags, size=UPRIGHT, **more):
    return library.add(jpeg((number * 9 % 255, number * 31 % 255, 90), size=size), tags=list(tags), **({"private": 0} | more))["id"]


def moment(**more):
    return plan.put_moment({"day": "weekday", "start": "12:00", "name": "Gallery", "show": "collage"} | more)


def chosen(limits=(), **display):
    now = plan.at(datetime(2026, 7, 15, 13), 1)
    return plan.choose(now, {"id": 1, "shows_private": False} | display, library.find(), facts={}, every_rule=[], limits=limits)


def ids(choice):
    return {picture["id"] for picture in choice.pictures}


def test_a_map_becomes_fields():
    large, small, day = collage.fields("a a b\na a 0")
    assert (large.x, large.y, large.height) == (48, 48, 984) and large.width > 2 * small.width
    assert day.name == collage.DATE and day.x == small.x and day.y > small.y


@pytest.mark.parametrize("text", ["", "a b\na", "a b\nb a", "a", "a 0"])
def test_a_wrong_map_is_refused(text):
    with pytest.raises(ValueError):
        collage.fields(text)


def test_every_shipped_layout_can_be_used(home):
    assert set(collage.layouts()) == {"side-by-side", "one-large", "mixed"}


def test_the_pictures_share_a_subject_and_a_style(home):
    sea = {add(n, "sea", "calm", "photo") for n in range(1, 5)}
    for n in range(5, 9):  # another subject, another style, and the sea only far behind
        add(n, "city", "calm", "photo")
    add(9, "sea", "painting")
    behind = add(10, "sea", "dogs", "photo")
    library.change([behind], {"side_tags": ["sea"]})
    first = library.get(min(sea))
    for seed in "abcdefgh":
        _, pictures = collage.make(first, library.find(), seed, lambda p: 0, "side-by-side")
        found = {p["id"] for p in pictures}
        assert len(found) == 3 and first["id"] in found and found <= sea and behind not in found


def test_a_mood_alone_does_not_bring_pictures_together(home):
    for n in range(1, 8):
        add(n, "calm", "modern", "photo")
    assert collage.make(library.find()[0], library.find(), "x", lambda p: 0) is None


def test_too_few_pictures_hang_one(home):
    add(1, "sea"), add(2, "sea")
    moment()
    found = chosen()
    assert found.picture and not found.pictures


def test_no_picture_that_may_not_hang_gets_into_a_collage(home):
    fine = {add(n, "sea") for n in range(1, 4)}
    add(4, "sea", private=1)
    library.change([add(5, "sea")], {"never": True})
    add(6, "sea", "winter")
    moment()
    assert ids(chosen()) == fine


def test_a_rule_for_art_alone_leaves_upright_pictures_to_the_collage(home):
    plan.put_custom_rule({"rule": "custom", "settings": {"show": "art", "day": "any", "use": "only", "tags": ["wide"]}})
    add(9, "sea", size=WIDE)
    for n in range(1, 4):
        add(n, "sea")
    moment(layout="side-by-side")
    choices = [chosen(plan.limits(), id=number) for number in range(1, 9)]
    assert any(len(choice.pictures) == 3 for choice in choices)


def test_a_rule_counts_for_every_picture_and_one_passed_over_allows_no_collage(home):
    plan.put_custom_rule({"rule": "custom", "settings": {"show": "collage", "day": "any", "use": "never", "tags": ["adult"]}})
    adult = {add(n, "sea", "adult") for n in range(1, 5)}
    moment()
    assert chosen(plan.limits()).picture["id"] in adult and not chosen(plan.limits()).pictures
    fine = {add(n, "sea") for n in range(5, 8)}
    assert ids(chosen(plan.limits())) == fine


def test_a_fixed_layout_is_used_and_an_unknown_one_refused(home):
    for n in range(1, 12):
        add(n, "sea", size=UPRIGHT)
    number = moment(layout="one-large")
    assert chosen().layout == "one-large" and len(chosen().pictures) == 6
    plan.put_moment({"layout": "side-by-side"}, number)
    assert chosen().layout == "side-by-side"
    with pytest.raises(plan.Wrong):
        plan.put_moment({"layout": "gone"}, number)


def test_a_collage_hangs_stays_and_counts_every_picture(tv):  # noqa: F811
    for n in range(1, 10):
        add(n, "sea")
    daytime = next(m for m in plan.moments() if m["day"] == "weekday" and m["name"] == "Daytime")
    plan.put_moment({"show": "collage", "tags": ["sea"], "layout": "side-by-side"}, daytime["id"])
    first = tv.check(NOON)
    assert first["state"] == "showing" and tv.state is TvState.ART and len(first["pictures"]) == 3
    assert tv.check(NOON + timedelta(minutes=5))["pictures"] == first["pictures"] and tv.names().count("upload") == 1
    assert {p["id"] for p in library.find() if p["shown"]} == set(first["pictures"])
    gone = next(number for number in first["pictures"] if number != first["picture"])
    library.change([gone], {"never": True})
    after = tv.check(NOON + timedelta(minutes=6))
    assert gone not in after["pictures"] and len(after["pictures"]) == 3
    tomorrow = tv.check(NOON + timedelta(days=1))
    assert not set(tomorrow["pictures"]) & set(after["pictures"])


def test_a_collage_is_drawn_with_the_date(home):
    for n in range(1, 9):
        add(n, "sea")
    number, pictures = collage.make(library.find()[0], library.find(), "x", lambda p: 0, "one-large")
    looks = [engine.look.resolve({}, {}, {"trim": 2}) for _ in pictures]
    found, places = collage.layouts()[number]
    page = render.collage(places, found.whole, pictures, looks, kit.Home(datetime(2026, 7, 15), "de"))
    assert page.html.count("<img") == 6 and "Mittwoch" in page.html and page.html.count("inset(2%)") == 6
    assert render.jpeg(page).stat().st_size > 10_000


def test_a_broken_layout_is_left_out(home):
    folder = db.data_dir() / "layouts"
    folder.mkdir(exist_ok=True)
    (folder / "bad.py").write_text('from wandbild.kit import layout\n@layout("bad", "Bad")\ndef bad():\n    return "a b\\nb a"\n')
    (folder / "pair.py").write_text('from wandbild.kit import layout\n@layout("pair", "Pair", whole=True)\ndef pair():\n    return "a b"\n')
    assert "bad" not in collage.layouts() and "pair" in collage.layouts()
