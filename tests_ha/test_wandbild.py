"""The integration in a real Home Assistant, with invented answers from Wandbild."""
import copy
from datetime import timedelta

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import CONF_API_KEY, CONF_URL
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

from custom_components.wandbild.api import address
from custom_components.wandbild.const import DOMAIN

URL = "http://192.0.2.10:9100"
HALL = {
    "id": 1, "name": "Hall", "kind": "samsung-frame", "kind_name": "Samsung Frame", "enabled": True, "needs": None, "hold": None,
    "now": {"state": "showing", "key": "a", "show": "art", "name": "Evening", "picture": 5, "until": "2026-07-01T22:00:00",
            "why": {"kind": "moment"}},
    "picture": {"id": 5, "title": "Lake", "artist": "A. Painter", "date": "1880", "tags": ["lake", "evening"]},
    "next": {"name": "Night", "start": "2026-07-01T22:00:00"}, "next_picture": None,
}


@pytest.fixture
def wandbild(aioclient_mock):
    """Answers like Wandbild; `displays` can be changed by a test."""
    class Fake:
        displays = [copy.deepcopy(HALL)]
        status = 200
        mock = aioclient_mock

        def calls(self, method):
            return [(str(url.path), data) for verb, url, data, _ in aioclient_mock.mock_calls if verb.upper() == method]

        def answer(self):
            aioclient_mock.clear_requests()
            aioclient_mock.get(f"{URL}/api/v1/today", json={"displays": self.displays}, status=self.status)
            for number in (1, 2):
                aioclient_mock.get(f"{URL}/api/v1/displays/{number}/wall.jpg", content=b"\xff\xd8 wall")
                aioclient_mock.post(f"{URL}/api/v1/displays/{number}/another", json={"ok": True})
                aioclient_mock.post(f"{URL}/api/v1/displays/{number}/hold", json={"ok": True})
                aioclient_mock.delete(f"{URL}/api/v1/displays/{number}/hold", json={"ok": True})
    fake = Fake()
    fake.displays = [copy.deepcopy(HALL)]
    fake.answer()
    return fake


async def added(hass):
    entry = MockConfigEntry(domain=DOMAIN, title="Wandbild", data={CONF_URL: URL, CONF_API_KEY: "key"})
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def later(hass, seconds=31):
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=seconds))
    await hass.async_block_till_done(wait_background_tasks=True)


async def test_a_display_appears_with_what_it_shows_and_why(hass, wandbild):
    await added(hass)
    status = hass.states.get("sensor.hall_status")
    assert status.state == "showing" and status.attributes["moment"] == "Evening" and status.attributes["next"] == "Night"
    picture = hass.states.get("sensor.hall_picture")
    assert picture.state == "Lake" and picture.attributes["artist"] == "A. Painter" and picture.attributes["tags"] == ["lake", "evening"]
    assert hass.states.get("sensor.hall_reason").state == "moment"
    assert {state.entity_id for state in hass.states.async_all("button")} == {
        "button.hall_another_picture", "button.hall_back_to_the_plan", "button.hall_go_dark"}
    assert all(headers["Authorization"] == "Bearer key" for *_, headers in wandbild.mock.mock_calls)


@pytest.mark.parametrize(("button", "method", "call"), [
    ("another_picture", "POST", ("/api/v1/displays/1/another", None)),
    ("back_to_the_plan", "DELETE", ("/api/v1/displays/1/hold", None)),
    ("go_dark", "POST", ("/api/v1/displays/1/hold", {"rest": True}))])
async def test_each_button_does_its_one_thing(hass, wandbild, button, method, call):
    await added(hass)
    await hass.services.async_call("button", "press", {"entity_id": f"button.hall_{button}"}, blocking=True)
    assert wandbild.calls(method) == [call]
    await later(hass, 5)
    assert len(wandbild.calls("GET")) == 2, "the result shows at once"


async def test_a_button_that_fails_says_so(hass, wandbild):
    await added(hass)
    wandbild.mock.clear_requests()
    wandbild.mock.post(f"{URL}/api/v1/displays/1/another", status=500)
    with pytest.raises(HomeAssistantError, match="Wandbild did not do it"):
        await hass.services.async_call("button", "press", {"entity_id": "button.hall_another_picture"}, blocking=True)


@pytest.mark.parametrize(("change", "status"), [
    ({"now": {"state": "in_use"}}, "in_use"), ({"now": {"state": "off_by_hand"}}, "off"), ({"now": {"state": "rest"}}, "resting"),
    ({"enabled": False}, "paused"), ({"needs": "pairing"}, "not_connected"), ({"now": None}, "unknown"),
    ({"now": {"state": "something new"}}, "unknown")])
async def test_a_display_that_shows_no_art_names_no_picture(hass, wandbild, change, status):
    wandbild.displays[0] |= change
    wandbild.answer()
    await added(hass)
    assert hass.states.get("sensor.hall_status").state == status
    assert hass.states.get("sensor.hall_picture").state == "unknown" and hass.states.get("sensor.hall_reason").state == "unknown"


async def test_the_wall_is_fetched_once_for_each_picture(hass, wandbild, hass_client):
    await added(hass)
    web = await hass_client()

    async def wall():
        answer = await web.get("/api/image_proxy/image.hall_on_the_wall")
        return answer.status, await answer.read()
    before = hass.states.get("image.hall_on_the_wall").state
    assert await wall() == (200, b"\xff\xd8 wall") and await wall() == (200, b"\xff\xd8 wall")
    fetched = [path for path, _ in wandbild.calls("GET") if path.endswith("wall.jpg")]
    assert len(fetched) == 1
    await later(hass)
    assert hass.states.get("image.hall_on_the_wall").state == before, "the same picture is not a new one"
    wandbild.displays[0]["now"]["picture"] = 6
    wandbild.answer()
    await later(hass, 62)
    assert hass.states.get("image.hall_on_the_wall").state != before
    wandbild.displays[0]["now"] = {"state": "rest"}
    wandbild.answer()
    await later(hass, 93)
    assert (await wall())[0] == 500, "a dark display has no picture"


async def test_displays_come_and_go(hass, wandbild):
    entry = await added(hass)
    wandbild.displays.append(copy.deepcopy(HALL) | {"id": 2, "name": "Kitchen"})
    wandbild.answer()
    await later(hass)
    assert hass.states.get("sensor.kitchen_picture").state == "Lake"
    del wandbild.displays[0]
    wandbild.answer()
    await later(hass, 62)
    assert hass.states.get("sensor.hall_status") is None
    names = [device.name for device in dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)]
    assert names == ["Kitchen"]
    wandbild.displays[0]["name"] = "Dining room"
    wandbild.displays.append(copy.deepcopy(HALL))
    wandbild.answer()
    await later(hass, 93)
    assert hass.states.get("sensor.hall_status").state == "showing", "a display that comes back is there again"
    names = {device.name for device in dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)}
    assert names == {"Dining room", "Hall"}


async def test_wandbild_is_away_and_comes_back(hass, wandbild):
    await added(hass)
    wandbild.status = 502
    wandbild.answer()
    await later(hass)
    assert hass.states.get("sensor.hall_status").state == "unavailable"
    wandbild.status = 200
    wandbild.answer()
    await later(hass, 62)
    assert hass.states.get("sensor.hall_status").state == "showing"


@pytest.mark.parametrize("display", [{"id": 1}, HALL | {"now": ["showing"]}, HALL | {"id": "1"}, HALL | {"now": {"why": "so"}}, "Hall"])
async def test_another_server_is_not_taken_for_wandbild(hass, wandbild, display):
    wandbild.mock.clear_requests()
    wandbild.mock.get(f"{URL}/api/v1/today", json={"displays": [display]})
    assert (await added(hass)).state is ConfigEntryState.SETUP_RETRY


async def test_adding_it_step_by_step(hass, wandbild):
    flow = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    assert flow["type"] is FlowResultType.FORM

    async def enter(url, key="key"):
        return await hass.config_entries.flow.async_configure(flow["flow_id"], {CONF_URL: url, CONF_API_KEY: key})
    assert (await enter("ftp://192.0.2.10"))["errors"] == {CONF_URL: "no_address"}
    wandbild.status = 401
    wandbild.answer()
    assert (await enter(URL))["errors"] == {CONF_API_KEY: "wrong_key"}
    wandbild.status = 302
    wandbild.answer()
    assert (await enter(URL))["errors"] == {"base": "no_answer"}
    wandbild.status = 200
    wandbild.answer()
    done = await enter("192.0.2.10:9100/#/today", " key ")
    assert done["type"] is FlowResultType.CREATE_ENTRY and done["data"] == {CONF_URL: URL, CONF_API_KEY: "key"}
    await hass.async_block_till_done()
    flow = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    assert (await enter(URL + "/"))["reason"] == "already_configured"


async def test_a_replaced_key_asks_for_the_new_one(hass, wandbild):
    entry = await added(hass)
    wandbild.status = 401
    wandbild.answer()
    await later(hass)
    [flow] = hass.config_entries.flow.async_progress()
    assert flow["context"]["source"] == "reauth"
    wrong = await hass.config_entries.flow.async_configure(flow["flow_id"], {CONF_API_KEY: "old"})
    assert wrong["errors"] == {CONF_API_KEY: "wrong_key"}
    wandbild.status = 200
    wandbild.answer()
    done = await hass.config_entries.flow.async_configure(flow["flow_id"], {CONF_API_KEY: "new"})
    assert done["reason"] == "reauth_successful" and entry.data[CONF_API_KEY] == "new"
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED


async def test_it_can_be_removed(hass, wandbild):
    entry = await added(hass)
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert entry.state is ConfigEntryState.NOT_LOADED


@pytest.mark.parametrize(("text", "url"), [
    ("192.0.2.10:9100", URL), (f" {URL}/#/setup ", URL), ("https://art.example.org/", "https://art.example.org"),
    ("http://me:secret@art.example.org", "http://art.example.org")])
def test_an_address_as_people_copy_it(text, url):
    assert address(text) == url


@pytest.mark.parametrize("text", ["", "http://", "file:///etc/passwd", "ftp://x"])
def test_no_address(text):
    with pytest.raises(ValueError):
        address(text)
