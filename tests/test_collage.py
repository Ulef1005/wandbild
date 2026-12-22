"""Several pictures on one wall: which belong together, how a layout is read, and that every rule still counts."""
import os
from datetime import datetime, timedelta

import pytest

from pictures import jpeg
from wandbild import collage, db, engine, kit, library, plan, render
from wandbild.__main__ import main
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


@pytest.mark.parametrize("text, says", [("", "same number"), ("a b\na", "same number"), ("a b\nb a", "rectangle"),
                                        ("a", "2 to"), ("a 0", "2 to")])
def test_a_wrong_map_is_refused(text, says):
    with pytest.raises(ValueError, match=says):
        collage.fields(text)


def test_every_shipped_layout_can_be_used(home):
    assert set(collage.layouts()) == {"side-by-side", "one-large", "mixed"}


def test_the_pictures_share_a_subject_and_the_same_style_when_enough_have_it(home):
    sea = {add(n, "sea", "calm", "photo") for n in range(1, 5)}
    for n in range(5, 9):  # another subject, another style, and the sea only far behind
        add(n, "city", "calm", "photo")
    add(9, "sea", "painting")
    behind = add(10, "sea", "dogs", "photo")
    library.change([behind], {"side_tags": ["sea"]})
    first = library.get(min(sea))
    for seed in "abcdefgh":
        _, pictures, _ = collage.make(first, library.find(), seed, lambda p: 0, "side-by-side")
        found = {p["id"] for p in pictures}
        assert len(found) == 3 and first["id"] in found and found <= sea and behind not in found


def test_a_mood_alone_does_not_bring_pictures_together(home):
    alike = [add(n, "calm", "modern", "summer", "weather:heatwave", "photo") for n in range(1, 8)]
    assert collage.make(library.find()[0], library.find(), "x", lambda p: 0) is None
    library.change(alike, {"add_tags": ["sea"]})
    assert collage.make(library.find()[0], library.find(), "x", lambda p: 0)


def test_every_picture_fits_the_moment_and_the_rule_that_chose_the_first(home):
    evening = {add(n, "sea", "evening") for n in range(1, 4)}
    snow = {add(n, "sea", "snow") for n in range(4, 7)}
    for n in range(7, 15):
        add(n, "sea")
    moment(tags=["evening"])
    assert ids(chosen()) == evening
    now, rule = plan.at(datetime(2026, 7, 15, 13), 1), next(r for r in plan.rules() if r["id"] == "snow")
    found = plan.choose(now, {"id": 1, "shows_private": False}, library.find(), facts={"weather": "snow"}, every_rule=[rule])
    assert found.why == {"kind": "rule", "rule": "snow"} and ids(found) == snow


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


def test_out_of_season_only_one_picture_hangs(home):
    for n in range(1, 6):
        add(n, "sea", "winter")
    moment()
    assert chosen().picture and not chosen().pictures


def test_a_rule_for_art_alone_leaves_upright_pictures_to_the_collage(home):
    plan.put_custom_rule({"rule": "custom", "settings": {"show": "art", "day": "any", "use": "only", "tags": ["wide"]}})
    add(9, "sea", size=WIDE)
    for n in range(1, 4):
        add(n, "sea")
    moment(layout="side-by-side")
    choices = [chosen(plan.limits(), id=number) for number in range(1, 9)]
    assert any(len(choice.pictures) == 3 for choice in choices)
    plan.put_custom_rule({"settings": {"show": "any"}}, 1)
    assert not any(chosen(plan.limits(), id=number).pictures for number in range(1, 9))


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
    assert {p["id"]: p["shown"] for p in library.find() if p["shown"]} == dict.fromkeys(first["pictures"], 1)
    gone = next(number for number in first["pictures"] if number != first["picture"])
    library.change([gone], {"never": True})
    after = tv.check(NOON + timedelta(minutes=6))
    assert gone not in after["pictures"] and len(after["pictures"]) == 3
    assert all(library.get(number)["shown"] == 1 for number in after["pictures"])
    tomorrow = tv.check(NOON + timedelta(days=1))
    assert not set(tomorrow["pictures"]) & set(after["pictures"])


def test_a_member_that_is_replaced_is_counted_though_the_first_picture_stays(tv):  # noqa: F811
    numbers = [add(n, "sea") for n in range(1, 6)]
    for members in (numbers[:3], [numbers[0], *numbers[3:]]):
        engine._seen(tv.number, {"key": "k", "picture": numbers[0], "pictures": members}, NOON + timedelta(minutes=members[1]))
    assert [library.get(number)["shown"] for number in numbers] == [1, 1, 1, 1, 1]


def test_a_layout_that_changes_while_it_hangs_is_chosen_again(tv):  # noqa: F811
    folder = db.data_dir() / "layouts"
    folder.mkdir(exist_ok=True)
    text = 'from wandbild.kit import layout\n@layout("own", "Own")\ndef own():\n    return "{}"\n'
    (folder / "own.py").write_text(text.format("a b"))
    for n in range(1, 10):
        add(n, "sea")
    daytime = next(m for m in plan.moments() if m["day"] == "weekday" and m["name"] == "Daytime")
    plan.put_moment({"show": "collage", "tags": ["sea"], "layout": "own"}, daytime["id"])
    assert len(tv.check(NOON)["pictures"]) == 2
    (folder / "own.py").write_text(text.format("a b c"))
    os.utime(folder / "own.py", (1, 1))
    after = tv.check(NOON + timedelta(minutes=1))
    assert after["state"] == "showing" and len(after["pictures"]) == 3
    assert engine.draw(engine.walls.get(tv.number), after).html.count("<img") == 3
    (folder / "own.py").write_text(text.format("a\\na\\nb\\nc"))  # three fields still, far too flat for upright pictures
    os.utime(folder / "own.py", (2, 2))
    assert engine.draw(engine.walls.get(tv.number), after).html.count("<img") == 1
    assert "pictures" not in tv.check(NOON + timedelta(minutes=2))


def test_a_collage_is_drawn_with_the_date(home):
    for n in range(1, 9):
        add(n, "sea")
    library.change([library.find()[0]["id"]], {"focus_x": 0.2})
    number, pictures, _ = collage.make(library.find()[0], library.find(), "x", lambda p: 0, "one-large")
    looks = [engine.look.resolve({}, {}, {"trim": 2}) for _ in pictures]
    found, places = collage.layouts()[number]
    page = render.collage(places, found.whole, pictures, looks, kit.Home(datetime(2026, 7, 15), "de"))
    assert page.html.count("<img") == 6 and "Mittwoch" in page.html and page.html.count("inset(2%)") == 6
    assert "object-position:20% 50%" in page.html
    assert render.jpeg(page).stat().st_size > 10_000


def test_a_broken_layout_is_left_out(home, capsys):
    folder = db.data_dir() / "layouts"
    folder.mkdir(exist_ok=True)
    (folder / "bad.py").write_text('from wandbild.kit import layout\n@layout("bad", "Bad")\ndef bad():\n    return "a b\\nb a"\n')
    (folder / "pair.py").write_text('from wandbild.kit import layout\n@layout("pair", "Pair", whole=True)\ndef pair():\n    return "a b"\n')
    assert "bad" not in collage.layouts() and "pair" in collage.layouts()
    assert main(["check"]) == 1
    wrong = [line for line in capsys.readouterr().out.splitlines() if line.startswith("WRONG")]
    assert len(wrong) == 1 and "bad" in wrong[0] and "rectangle" in wrong[0]
    with pytest.raises(plan.Wrong):
        moment(layout="bad")


def test_the_week_names_every_picture_of_a_collage_that_hangs_and_of_the_next(home):
    numbers = [add(n, "sea") for n in range(1, 8)]
    moment(layout="side-by-side")
    display = {"id": 1, "shows_private": False, "now": {"picture": numbers[0], "pictures": [*numbers[:3], 999], "why": {"kind": "moment"}}}
    days = plan.week(display, datetime(2026, 7, 15, 13), facts={}, days=2)
    today, tomorrow = (next(row for row in day["moments"] if row["name"] == "Gallery") for day in days)
    assert today["pictures"] == numbers[:3]  # one that was removed since is left out
    assert len(tomorrow["pictures"]) == 3 and tomorrow["picture"] in tomorrow["pictures"]


ONLY_WIDE = {"rule": "custom", "settings": {"show": "art", "day": "any", "use": "only", "tags": ["wide"]}}
CHRISTMAS = {"id": "christmas", "tags": ["christmas"], "from": "07-01", "to": "07-31", "enabled": True}


def test_a_single_picture_in_a_collage_moment_obeys_the_rules_for_art_alone(home):
    plan.put_custom_rule(ONLY_WIDE)
    add(1, "sea")
    add(2, "cats")
    wide = add(3, "dogs", size=WIDE)
    moment()
    for number in range(1, 9):
        choice = chosen(plan.limits(), id=number)
        assert choice.picture["id"] == wide and not choice.pictures


def test_a_collage_looks_for_a_first_picture_that_has_company(home):
    sea = {add(n, "sea") for n in range(1, 4)}
    for n, tag in enumerate(("cats", "dogs", "city", "flowers"), 4):
        add(n, tag)
    moment(layout="side-by-side")
    assert all(ids(chosen(id=number)) == sea for number in range(1, 9))


def test_an_occasion_with_few_pictures_for_the_moment_takes_all_of_its_own(home, monkeypatch):
    monkeypatch.setattr(plan, "applies", lambda rule, *_: True)
    lone = add(1, "christmas", "evening", "cats")
    market = {add(n, "christmas", "city") for n in range(2, 5)}
    moment(layout="side-by-side", tags=["evening"])
    now = plan.at(datetime(2026, 7, 15, 13), 1)
    for number in range(1, 9):
        choice = plan.choose(now, {"id": number, "shows_private": False}, library.find(), facts={}, every_rule=[CHRISTMAS])
        assert len(choice.pictures) == 3 and ids(choice) <= {lone, *market} and choice.why["rule"] == "christmas"
    alone = plan.at(datetime(2026, 7, 15, 13), 1)
    alone.moment["show"] = "art"
    assert plan.choose(alone, {"id": 1, "shows_private": False}, library.find(), facts={}, every_rule=[CHRISTMAS]).picture["id"] == lone


def test_a_collage_takes_one_tag_of_the_moment_and_another_one_later(home):
    cats, sea = {add(n, "cats") for n in range(1, 4)}, {add(n, "sea") for n in range(4, 7)}
    moment(layout="side-by-side", tags=["cats", "sea"])
    seen = {(choice.tag, frozenset(ids(choice))) for choice in (chosen(id=number) for number in range(1, 20))}
    assert seen == {("cats", frozenset(cats)), ("sea", frozenset(sea))}


def test_a_tag_brings_styles_together_when_one_style_has_too_few(home):
    mixed = {add(1, "cats", "photo"), add(2, "cats", "painting"), add(3, "cats", "illustration")}
    moment(layout="side-by-side", tags=["cats"])
    assert ids(chosen()) == mixed


def test_a_tag_of_the_moment_may_be_a_mood_but_not_one_far_behind(home):
    calm = {add(n, "calm") for n in range(1, 4)}
    library.change([add(4, "calm", "city")], {"side_tags": ["calm"]})
    moment(layout="side-by-side", tags=["calm"])
    assert all(ids(chosen(id=number)) == calm and chosen(id=number).tag == "calm" for number in range(1, 9))
