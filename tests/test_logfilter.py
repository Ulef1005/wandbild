"""Control characters in a logged path cannot start a new line in the log."""
import asyncio
import logging
from types import SimpleNamespace

from fastapi.responses import Response

from test_app import app, door  # noqa: F401 - fixtures
from wandbild import app as module
from wandbild import logfilter


def test_safe_escapes_control_characters():
    cleaned = logfilter.safe("/a\nb\rc\x00\x1f\x7f\x85\u2028\u2029")
    for char in ("\n", "\r", "\x85", "\u2028", "\u2029"):
        assert char not in cleaned
    assert cleaned == r"/a\x0ab\x0dc\x00\x1f\x7f\x85\u2028\u2029"


def test_no_query_escapes_control_characters_in_arguments():
    item = logfilter.NoQuery()
    record = logging.LogRecord("wandbild.access", logging.INFO, __file__, 1, "%s %s %s", ("POST", "/a\nb\rc?token=1", 404), None)
    assert item.filter(record)
    assert "\n" not in record.getMessage() and "\r" not in record.getMessage()
    assert record.args == ("POST", r"/a\x0ab\x0dc", 404)
    named = logging.LogRecord("wandbild.access", logging.INFO, __file__, 1, "%(path)s", ({"path": "/a\nb?x=1"},), None)
    assert item.filter(named)
    assert named.args == {"path": r"/a\x0ab"}


def test_no_query_cleans_named_arguments_in_the_message():
    # LogRecord takes a mapping as the only item of the arguments, as logger.info("%(path)s", {...}) passes it
    record = logging.LogRecord("wandbild.access", logging.INFO, __file__, 1, "%(path)s", ({"path": "/x?token=1\nz"},), None)
    assert isinstance(record.args, dict)
    assert logfilter.NoQuery().filter(record)
    message = record.getMessage()
    assert "?token" not in message and "\n" not in message
    assert message == r"/x\x0az"


def test_line_break_in_request_path_is_escaped_by_middleware(app, caplog, monkeypatch):  # noqa: F811
    """The middleware itself escapes control characters and line breaks in POST paths, even without NoQuery.

    Python's urlsplit drops raw CR/LF inside starlette.datastructures.URL, so the TestClient POST also
    carries U+0085 and U+2028 to prove the middleware escapes the path, while the direct _around call
    checks raw CR/LF.
    """
    logger = logging.getLogger("wandbild.access")
    monkeypatch.setattr(logger, "filters", [item for item in logger.filters if not isinstance(item, logfilter.NoQuery)])
    with caplog.at_level(logging.INFO, logger="wandbild.access"):
        app.post("/api/v1/x%0Afake%0D%0Aline%C2%85end%E2%80%A8sep")
    assert len(caplog.records) == 1
    message = caplog.records[0].getMessage()
    for char in ("\n", "\r", "\x85", "\u2028"):
        assert char not in message
    assert r"\x85" in message and r"\u2028" in message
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
