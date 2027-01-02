"""Control characters in a logged path cannot start a new line in the log."""
import asyncio
import logging
from types import SimpleNamespace

from fastapi.responses import Response

from test_app import app, door  # noqa: F401 - fixtures
from wandbild import app as module
from wandbild import logfilter


def test_safe_escapes_control_characters():
    cleaned = logfilter.safe("/a\nb\rc\x00\x1f\x7f")
    assert "\n" not in cleaned and "\r" not in cleaned
    assert cleaned == r"/a\x0ab\x0dc\x00\x1f\x7f"


def test_no_query_escapes_control_characters_in_arguments():
    item = logfilter.NoQuery()
    record = logging.LogRecord("wandbild.access", logging.INFO, __file__, 1, "%s %s %s", ("POST", "/a\nb\rc?token=1", 404), None)
    assert item.filter(record)
    assert "\n" not in record.getMessage() and "\r" not in record.getMessage()
    assert record.args == ("POST", r"/a\x0ab\x0dc", 404)
    named = logging.LogRecord("wandbild.access", logging.INFO, __file__, 1, "%(path)s", ({"path": "/a\nb?x=1"},), None)
    assert item.filter(named)
    assert named.args == {"path": r"/a\x0ab"}


def test_line_break_in_request_path_is_escaped_in_the_log(app, caplog):  # noqa: F811
    with caplog.at_level(logging.INFO, logger="wandbild.access"):
        app.post("/api/v1/x%0Afake%0D%0Aline")
    assert caplog.records
    assert all("\n" not in record.getMessage() and "\r" not in record.getMessage() for record in caplog.records)
    caplog.clear()
    fake_request = SimpleNamespace(
        method="POST",
        headers={},
        url=SimpleNamespace(path="/api/v1/x\nfake\r\nline"),
    )

    async def call_next(request):
        return Response(status_code=404)

    with caplog.at_level(logging.INFO, logger="wandbild.access"):
        asyncio.run(module._around(fake_request, call_next))
    assert len(caplog.records) == 1
    message = caplog.records[0].getMessage()
    assert "\n" not in message and "\r" not in message
    assert r"\x0a" in message and r"\x0d" in message
