"""A log filter that cuts the query string off a logged path (#52): a display token may travel in `?token=`."""
from __future__ import annotations

import logging
import re

QUERY = re.compile(r"\?[^\s\"']*|(?<=/screen/)[^/\s\"']+")


class NoQuery(logging.Filter):
    """Removes `?…` from the message and from every string argument of a record (uvicorn's access record carries the
    full path as an argument)."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = QUERY.sub("", record.msg)
        if isinstance(record.args, tuple):
            record.args = tuple(QUERY.sub("", arg) if isinstance(arg, str) else arg for arg in record.args)
        elif isinstance(record.args, dict):
            record.args = {key: QUERY.sub("", arg) if isinstance(arg, str) else arg for key, arg in record.args.items()}
        return True


def install() -> None:
    """On uvicorn's access log (off in run.py, but a different launcher may turn it on) and the app's own loggers."""
    for name in ("uvicorn.access", "wandbild.access"):
        logger = logging.getLogger(name)
        if not any(isinstance(item, NoQuery) for item in logger.filters):
            logger.addFilter(NoQuery())
