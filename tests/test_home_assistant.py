"""The Home Assistant integration speaks with this version of Wandbild. How it behaves in Home Assistant is in tests_ha/."""
import asyncio
import importlib.util
import json
import re
from pathlib import Path

import aiohttp
import pytest

from pictures import jpeg
from test_browser import server  # noqa: F401 - a fixture
from wandbild import __version__, auth, library, plan, walls

PLACE = Path(__file__).parents[1] / "custom_components" / "wandbild"


def part(name: str):
    spec = importlib.util.spec_from_file_location(f"ha_{name}", PLACE / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_it_reads_the_displays_and_its_buttons_work(server):  # noqa: F811
    auth.set_password("a-long-password")
    library.add(jpeg("red"), "Lake.jpg", private=0)
    number = walls.put({"kind": "web-screen", "name": "Hall"})
    for moment in plan.moments():
        plan.remove_moment(moment["id"])
    for day in ("weekday", "free"):
        plan.put_moment({"start": "00:00", "name": "Day", "day": day})
    api, const = part("api"), part("const")

    async def talk():
        async with aiohttp.ClientSession() as session:
            with pytest.raises(api.WrongKey):
                await api.Wandbild(session, server, "wrong").displays()
            wandbild = api.Wandbild(session, server, auth.new_key())
            display = (await wandbild.displays())[number]
            assert display["kind_name"] and const.status(display) in (*const.STATUSES, None)
            assert (await wandbild.wall(number)).startswith(b"\xff\xd8\xff")
            await wandbild.another(number)
            assert walls.get(number)["now"]["again"]
            await wandbild.go_dark(number)
            assert walls.get(number)["hold"]["show"] == "rest" and await wandbild.wall(number) is None
            await wandbild.back_to_plan(number)
            assert walls.get(number)["hold"] is None
            with pytest.raises(api.WandbildError):
                await wandbild.another(99)
    asyncio.run(talk())


def test_the_key_follows_no_redirect():
    from aiohttp import web
    api, asked = part("api"), []

    async def answer(request):
        asked.append(request.path)
        raise web.HTTPFound("/elsewhere")

    async def talk():
        site = web.Application()
        site.router.add_get("/{path:.*}", answer)
        runner = web.AppRunner(site)
        await runner.setup()
        await web.TCPSite(runner, "127.0.0.1", 0).start()
        try:
            async with aiohttp.ClientSession() as session:
                with pytest.raises(api.WandbildError):
                    await api.Wandbild(session, f"http://127.0.0.1:{runner.addresses[0][1]}", "key").displays()
        finally:
            await runner.cleanup()
    asyncio.run(talk())
    assert asked == ["/api/v1/today"]


def test_it_knows_every_state_the_app_knows():
    words = (PLACE.parents[1] / "web" / "words.js").read_text()
    states = set(re.findall(r"case '(\w+)'", words[words.index("switch (now.state)"):]))
    assert states and states == set(part("const").STATUS)


def test_every_language_says_the_same_and_the_version_fits():
    def keys(value, path=""):
        return {name for key, item in value.items() for name in keys(item, f"{path}/{key}")} if isinstance(value, dict) else {path}
    files = sorted((PLACE / "translations").glob("*.json"), key=lambda path: path.stem != "en")
    english, *others = [json.loads(path.read_text()) for path in files]
    assert others and all(keys(other) == keys(english) for other in others)
    states, const = english["entity"]["sensor"], part("const")
    assert set(states["status"]["state"]) == set(const.STATUSES) and set(states["reason"]["state"]) == set(const.REASONS)
    manifest = json.loads((PLACE / "manifest.json").read_text())
    assert manifest["version"] == __version__
    page = manifest["documentation"].removeprefix("https://ulef1005.github.io/wandbild/").strip("/")  # where the website has the docs
    assert page.startswith("docs/") and (PLACE.parents[1] / f"{page}.md").is_file()
