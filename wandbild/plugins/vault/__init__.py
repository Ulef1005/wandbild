"""The vault plug-in (wandbild-private#46 slice 4): imports the picture vault's cards again when the vault changed.

Every 10 minutes it hashes what the import reads: `cards.json`, the name, size and change time of every file in
`pictures/`, and the repo's word list. It runs the import only when that key differs from its last good data, so an
unchanged vault costs one read and a folder listing. The import reads the folder in place and never writes it
(wandbild.vault).

It runs unattended, so it never retires a card because it is missing from `cards.json` (a retirement is never undone,
wandbild-private ADR 0004): such cards are counted in `gone`, and a person retires them with `python -m wandbild.vault import`
(with `--retire-many` when more than half of the live cards, at least 5, would go). A card
the file marks `retired` is retired, as the file says. The counts describe the last import that ran, not the last
tick. An import that refuses the whole file (no accepted card), or would retire more than half of the live cards by
`retired` marks, raises, so the data turns old and the notice says so.
"""
import hashlib
import os
from pathlib import Path

from wandbild import store, vault

INTERVAL = 10 * 60  # seconds; old after 20 minutes without a good import
SETTINGS = {"APP_VAULT": ""}
REQUIRED = ("APP_VAULT",)  # not configured without it
SECRETS = ()
TIMEOUT = 120  # hashing every picture of a large vault on the first run


def folder_key(folder: Path) -> str:
    """What the import reads from the folder: cards.json, the pictures' names, sizes and times, the word list."""
    digest = hashlib.sha256((folder / "cards.json").read_bytes())
    pictures = folder / "pictures"
    if pictures.is_dir():
        for entry in sorted(pictures.iterdir(), key=lambda p: p.name):
            try:
                info = entry.stat()
            except OSError:
                continue
            digest.update(b"\0" + os.fsencode(entry.name) + f"\0{info.st_size}\0{info.st_mtime_ns}\0{info.st_ctime_ns}".encode())
    digest.update(b"\0words\0" + vault.WORDS_FILE.read_bytes())
    return digest.hexdigest()


def key(folder_part: str) -> str:
    """The folder's part (taken before an import, so a change made during it imports again) and which stored cards
    are retired (taken after it; the import command can change that without touching the folder)."""
    digest = hashlib.sha256(folder_part.encode())
    for card_id, row in sorted(store.vault_cards().items()):
        digest.update(f"\0{card_id}\0{row['retired_at'] or ''}".encode())
    return digest.hexdigest()


def fetch(settings, now):
    folder = Path(settings["APP_VAULT"]).expanduser()
    if not (folder / "cards.json").is_file():  # never a FIFO or a folder
        raise FileNotFoundError(f"no cards.json in {folder}")
    folder_part = folder_key(folder)
    sha = key(folder_part)
    last = store.plugin("vault")
    if last and isinstance(last[0], dict) and last[0].get("vault_key") == sha:
        return last[0]  # unchanged: nothing imported, the data counts as fresh
    result = vault.import_(folder, now=now, retire_gone=False)
    live = sum(1 for row in store.vault_cards().values() if not row["retired_at"])
    return {"cards": live, "added": result["added"], "updated": result["updated"], "retired": result["retired"],
            "gone": result["gone"], "refused": result["refused"], "vault_key": key(folder_part)}
