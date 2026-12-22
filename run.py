"""Run from the checkout with its virtual environment; exit 0 after a clean, signal-initiated shutdown.

uvicorn (since 0.29) re-raises SIGTERM/SIGINT after a graceful shutdown, so the process ends "killed by signal",
and the unit's wrapper, `op run`, reports a child killed by a signal as exit 255: systemd then records every
deliberate stop or restart as a failure. uvicorn re-raises into the handlers installed before it started, so a
no-op handler here turns that into a normal return. A crash still exits non-zero, and SIGKILL (an OOM kill) still
ends the process by signal, so Restart=on-failure keeps working. Taken from house-api's run.py (2026-10-23).
"""
import logging
import os
import signal
import sys

import uvicorn

AGAIN = False  # set when the app asks to be started again, after a restore
STARTUP_FAILURE = 3  # uvicorn's own exit code when the server never started


def main() -> int:
    handler = logging.StreamHandler()  # the root logger has none: one line per write goes to stderr, so to the journal
    handler.setFormatter(logging.Formatter("%(levelname)s %(name)s: %(message)s"))
    logging.getLogger("wandbild.access").addHandler(handler)
    server = uvicorn.Server(uvicorn.Config("wandbild.app:app", host=os.environ.get("APP_HOST", "127.0.0.1"),
                                           port=int(os.environ.get("APP_PORT") or "9100"),
                                           access_log=False))  # the app logs each write itself, without the query (#3)
    # Until uvicorn installs its own handlers, a stop signal asks the server to exit instead of being lost; after the
    # shutdown, uvicorn's re-raise lands here too and is absorbed. One process, no workers: the units set none.
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: setattr(server, "should_exit", True))
    from wandbild import backup

    def again() -> None:
        global AGAIN
        AGAIN = True
        server.should_exit = True
    backup.restart = again
    server.run()
    if AGAIN and server.started:  # the same process under the same number, so systemd and Docker see no stop
        os.execv(sys.executable, sys.orig_argv)
    return 0 if server.started else STARTUP_FAILURE


if __name__ == "__main__":
    sys.exit(main())
