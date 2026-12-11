"""The plug-in template (ADR 0013): copy this folder to start a new data source.

1. Copy `wandbild/plugins/_template/` to `wandbild/plugins/<your_id>/` (lower case, digits and `_`).
2. In plugin.json set `id` to the folder's name, then the name, description, settings, sizes, hosts and interval.
3. Write `fetch` below: return a dict, or raise on any failure (the last good data is kept).
4. Put invented data of the same shape in sample.json (plugin.json's `sample` names the file): never real family
   data. It lets the plug-in be shown without accounts or keys.
5. Copy tests/test_template_plugin.py to tests/test_<your_id>.py and change it to your plug-in.

docs/developer/add-a-plugin.md walks through each step. This folder is never loaded: its name starts with `_`.
"""
import json

from wandbild.plugins import http


def read_name(url: str) -> str:
    """The one call out, through the shared helper: bounded, retried, and failing with a kind (http.Offline,
    http.NotAllowed, http.RateLimited, http.ServerError, http.HTTPFailed). Three tries of 4 s plus the waits (3 s)
    make its deadline of 15 s, well under the manifest's timeout of 30; the helper cuts an attempt still
    talking to the server at that deadline (the name lookup and connecting are not: they are bounded by the resolver and the 4 s per address). Tests replace this function."""
    answer = json.loads(http.request(url, label="example", timeout=4))
    if not isinstance(answer, dict) or not isinstance(answer.get("name"), str):
        raise ValueError("example: the answer has no name")
    return answer["name"]


def fetch(settings, now):
    """Return the data as a dict, or `(data, as_of)` when the data has its own time. `settings` holds each setting of
    plugin.json by its key, a string. Raise on any failure: the runner logs it and keeps the last good data.

    A plug-in that calls a service uses only the hosts plugin.json lists, through `http.request`."""
    name = read_name(settings["url"]) if settings["url"] else settings["name"]
    mark = settings["mark"] if settings["style"] == "with emphasis" else ""
    return {"greeting": f"Hello, {name}{mark}", "invented": False}
