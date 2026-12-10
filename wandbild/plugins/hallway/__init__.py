"""The hallway plug-in (wandbild-private#35): the day's data the hallway display (TRMNL) already gathers.

A hallway display script on the host writes its payload to a file every few minutes; this plug-in reads that file, so Wandbild asks no
source a second time. The data's time is the file's modification time: a file that stopped changing shows as old.
"""
import json
import os
from datetime import datetime, timezone
from pathlib import Path

INTERVAL = 30 * 60  # seconds; old after an hour without a new file
SETTINGS = {"APP_HALLWAY_FILE": ""}
REQUIRED = ("APP_HALLWAY_FILE",)  # not configured without it
SECRETS = ()
TIMEOUT = 10


def fetch(settings, now):
    path = Path(settings["APP_HALLWAY_FILE"]).expanduser()
    if not path.is_file():  # never a FIFO or a folder, which could hang or fail later
        raise FileNotFoundError(f"no file at {path}")
    with path.open(encoding="utf-8") as file:
        as_of = datetime.fromtimestamp(os.fstat(file.fileno()).st_mtime, timezone.utc).astimezone(now.tzinfo)
        data = json.load(file)
    if not isinstance(data, dict):
        raise ValueError("the hallway file holds no JSON object")
    return data, as_of
