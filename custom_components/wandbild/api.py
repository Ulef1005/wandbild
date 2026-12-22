"""Wandbild's API, as far as Home Assistant needs it."""
from __future__ import annotations

import asyncio
import json

import aiohttp
from yarl import URL


class WandbildError(Exception):
    """Wandbild did not answer, or not as Wandbild does."""


class WrongKey(WandbildError):
    """The key for programs is wrong, or was replaced."""


def address(text: str) -> str:
    """The address a person copies from the browser, without what follows the host."""
    text = text.strip()
    url = URL(text if "://" in text else f"http://{text}")
    if url.scheme not in ("http", "https") or not url.host:
        raise ValueError("not an address")
    return str(url.origin())


class Wandbild:
    def __init__(self, session: aiohttp.ClientSession, url: str, key: str) -> None:
        self.url, self._session, self._key = url, session, key

    async def _call(self, method: str, path: str, body: dict | None = None) -> tuple[int, bytes]:
        try:
            async with asyncio.timeout(20), self._session.request(
                method, f"{self.url}/api/v1{path}", json=body, allow_redirects=False,  # the key goes to this address only
                headers={"Authorization": f"Bearer {self._key}"},
            ) as answer:
                if answer.status == 401:
                    raise WrongKey("the key was refused")
                return answer.status, await answer.read()
        except (aiohttp.ClientError, TimeoutError) as error:
            raise WandbildError(f"no answer: {type(error).__name__}") from error

    async def displays(self) -> dict[int, dict]:
        status, data = await self._call("GET", "/today")
        try:
            if status != 200:
                raise ValueError(status)
            found = {display["id"]: display for display in json.loads(data)["displays"]}
            for number, display in found.items():
                parts = [display["now"], display["picture"], display["next"], (display["now"] or {}).get("why")]
                if not (isinstance(number, int) and isinstance(display["name"], str) and all(isinstance(part, dict | None) for part in parts)):
                    raise TypeError("a display looks different")
                _ = display["enabled"], display["needs"]
        except (ValueError, KeyError, TypeError, AttributeError) as error:
            raise WandbildError("this is not Wandbild, or another version of it") from error
        return found

    async def wall(self, number: int) -> bytes | None:
        """What the display shows, as a small JPEG. None when it is dark."""
        status, data = await self._call("GET", f"/displays/{number}/wall.jpg")
        return data if status == 200 else None

    async def _do(self, method: str, path: str, body: dict | None = None) -> None:
        status, _ = await self._call(method, path, body)
        if status != 200:
            raise WandbildError(f"refused with status {status}")

    async def another(self, number: int) -> None:
        await self._do("POST", f"/displays/{number}/another")

    async def back_to_plan(self, number: int) -> None:
        await self._do("DELETE", f"/displays/{number}/hold")

    async def go_dark(self, number: int) -> None:
        await self._do("POST", f"/displays/{number}/hold", {"rest": True})

