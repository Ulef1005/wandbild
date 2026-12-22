"""The art settings check and defaults (#23 slice 1). Every value here is invented."""
import pytest

from wandbild import artsettings


def test_the_defaults_are_todays_look_and_a_copy_each_time():
    found = artsettings.defaults()
    assert found == {"wall": "slot", "frame": "solid", "frame_colour": "mat", "shadow_box": True, "art_full": "approved",
                     "label": {"artworks": True, "drawings": True, "photos": True, "posters": True}}
    found["label"]["photos"] = False
    assert artsettings.defaults()["label"]["photos"] is True
    assert artsettings.check({}) == artsettings.defaults()


def test_a_change_lies_over_the_base_and_changes_nothing_else():
    base = artsettings.check({"wall": "white", "label": {"photos": False}})
    found = artsettings.check({"art_full": "white-wall", "label": {"drawings": False}, "frame_colour": "#7A3B57"}, base)
    assert found["wall"] == "white" and found["art_full"] == "white-wall" and found["frame_colour"] == "#7a3b57"
    assert found["label"] == {"artworks": True, "drawings": False, "photos": False, "posters": True}
    assert base["art_full"] == "approved" and base["label"]["drawings"] is True


@pytest.mark.parametrize("bad, why", [
    ({"wall": "wood"}, "wall is one of"), ({"wall": None}, "wall is one of"),
    ({"frame": "carved"}, "frame is one of"), ({"frame": "texture"}, "frame is one of"),
    ({"frame": "gold"}, "frame is one of"),
    ({"frame_colour": "red"}, "frame_colour is mat or"), ({"frame_colour": "#12345"}, "frame_colour is mat or"),
    ({"frame_colour": "#7A3B57\n"}, "frame_colour is mat or"), ({"frame_colour": 7}, "frame_colour is mat or"),
    ({"shadow_box": "yes"}, "shadow_box is true or false"), ({"shadow_box": 1}, "shadow_box is true or false"),
    ({"art_full": "framed"}, "art_full is one of"),
    ({"label": True}, "label is an object"), ({"label": {"stamps": True}}, "label has no kind .stamps."),
    ({"label": {"photos": "no"}}, "label photos is true or false"),
    ({"volume": 3}, "unknown setting: .volume."),
])
def test_what_cannot_be_kept_is_refused_with_the_field_named(bad, why):
    with pytest.raises(artsettings.SettingsError, match=why):
        artsettings.check(bad)


def test_not_an_object_is_refused():
    for bad in (None, [], "slot", 3):
        with pytest.raises(artsettings.SettingsError, match="must be an object"):
            artsettings.check(bad)



def test_a_stored_base_is_checked_like_a_request_and_a_partial_one_is_made_whole():
    partial = {"wall": "white", "frame": "solid", "frame_colour": "mat", "art_full": "approved", "label": {"photos": False}}
    found = artsettings.check({"art_full": "white-wall"}, partial)
    assert found["shadow_box"] is True and found["wall"] == "white" and found["label"]["photos"] is False and found["label"]["posters"] is True
    for bad in ({"frame": "carved"}, {"volume": 3}, {"label": {"stamps": True}}, {"label": ["photos"]}, {"label": [["photos", "no"]]}, "slot"):
        with pytest.raises(artsettings.SettingsError):
            artsettings.check({}, bad)


def test_mixed_key_types_and_control_characters_are_refused_cleanly():
    with pytest.raises(artsettings.SettingsError, match="unknown setting"):
        artsettings.check({"volume": 3, 7: True})
    with pytest.raises(artsettings.SettingsError, match="label has no kind"):
        artsettings.check({"label": {"stamps": True, 7: True}})
    with pytest.raises(artsettings.SettingsError) as raised:
        artsettings.check({"frame": "carved\nretired 3 cards"})
    assert "\n" not in str(raised.value)
    with pytest.raises(artsettings.SettingsError) as raised:
        artsettings.check({"volume\nforged": 1})
    assert "\n" not in str(raised.value)


def test_the_textures_and_the_wood_frame_are_kept_and_wood_as_a_wall_is_not():
    """#24: three texture walls and the wood frame are values; `wood` stays invalid as a wall (the panel is `wood-panel`)."""
    for wall in ("plaster", "brick", "wood-panel"):
        assert artsettings.check({"wall": wall})["wall"] == wall
    assert artsettings.check({"frame": "wood"})["frame"] == "wood"
    for frame in ("carved-walnut", "carved-black", "carved-gilt"):
        assert artsettings.check({"frame": frame})["frame"] == frame
    with pytest.raises(artsettings.SettingsError, match="wall is one of"):
        artsettings.check({"wall": "wood"})
