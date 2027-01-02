"""The command line: python -m wandbild [command]

  (nothing)              start Wandbild
  add <folder>           add every picture of a folder and the folders in it
  check                  load every add-on and say what is wrong with it
  new-plugin <name>      write a plug-in to begin with, for example new-plugin "Tide times"
  new-display <name>     write a display adapter to begin with
  password               set a new password, when nobody knows the old one
  backup <file>          write a backup, also while Wandbild runs
  restore <file>         put a backup in the place of what is there; stop Wandbild first
  openapi                print the description of the API
"""
from __future__ import annotations

import getpass
import json
import keyword
import os
import re
import secrets
import sqlite3
import sys
import time
from pathlib import Path

STALE_PART = 24 * 60 * 60  # seconds before an abandoned .part file may be removed

PLUGIN = '''"""{name}: say here in one sentence what it shows."""
from wandbild.kit import Card, plugin, text


@plugin("{id}", "{name}", about="Say here what it shows", every="1h",
        settings=[text("place", "Place", help="For example Vienna")],
        sample={{"card": Card("{name}", "42", text="An example")}})
def {function}(settings, home):
    # Get something:   data = home.json("https://example.org/data.json")
    # Say nothing:     return None
    return Card("{name}", "42", text=settings["place"])
'''
DISPLAY = '''"""{name}: say here which display it is."""
from wandbild.kit import Display, Off, On, Unknown, display, text


@display("{id}", "{name}", about="Say here which display it is", settings=[text("address", "Address", help="For example 192.168.1.20")])
class {klass}(Display):
    def status(self):
        """Be honest here: Wandbild sends nothing to a display that is Off, InUse or Unknown."""
        return On()

    def show(self, jpeg):
        """Send the picture, a JPEG of 3840 x 2160, to self.settings["address"]."""
        (self.folder / "{id}.jpg").write_bytes(jpeg)  # replace this line

    # def wake(self): ...    leave both out when the display cannot be switched
    # def sleep(self): ...
'''


def _new(kind: str, name: str) -> int:
    from . import kit
    words = re.findall(r"[a-z0-9]+", name.lower())
    if not words or not words[0][0].isalpha() or not name.isprintable() or set('"\\{}') & set(name) or len("-".join(words)) not in range(2, 41) \
            or keyword.iskeyword("_".join(words)):
        print("Give it a name that begins with a letter, for example \"Tide times\".")
        return 1
    folder = next(place for place, own in kit.folders() if own and place.name == kit.KINDS[kind])
    path = folder / f"{'_'.join(words)}.py"
    if path.exists():
        print(f"{path} is already there.")
        return 1
    template = PLUGIN if kind == "plugin" else DISPLAY
    path.write_text(template.format(name=name, id="-".join(words), function="_".join(words),
                                    klass="".join(word.capitalize() for word in words)), encoding="utf-8")
    print(f"Written: {path}\nIt is in the app now: Setup, {'Cards' if kind == 'plugin' else 'Displays'}, Add. "
          "Change the file, and the app uses the new version at once.")
    return 0


def _check() -> int:
    from . import cards, collage, kit
    wrong = 0
    for kind in kit.KINDS:
        for item in kit.add_ons(kind).values():
            fault = ""
            if kind == "plugin":
                try:
                    if cards.sample(item.id) is None:
                        fault = "its sample shows no card"
                except Exception as error:  # noqa: BLE001 - whatever an add-on does, the check names it
                    fault = f"its sample fails: {error}"
            elif kind == "layout":
                try:
                    collage.fields(item.make())
                except Exception as error:  # noqa: BLE001 - as above
                    fault = f"its map cannot be used: {error}"
            wrong += bool(fault)
            print(f"{'ok   ' if not fault else 'WRONG'} {kind:8} {item.id:18} {fault or item.name}")
    for item in kit.problems():
        wrong += 1
        print(f"WRONG {item['folder']}/{item['file']}: {item['error']}")
    return min(wrong, 1)


def _remove_stale_parts(path: Path) -> None:
    cutoff = time.time() - STALE_PART
    pattern = re.compile(rf"\.{re.escape(path.name)}(?:\.\d+\.[0-9a-f]+)?\.part")
    try:
        entries = list(path.parent.iterdir())
    except OSError:
        return
    for old in entries:
        if not pattern.fullmatch(old.name):
            continue
        try:
            if not old.is_symlink() and old.is_file() and old.stat().st_mtime < cutoff:
                old.unlink(missing_ok=True)
        except OSError:
            pass


def _backup(path: Path) -> int:
    from . import backup
    if path.is_dir():
        path = path / backup.name()
    part = path.with_name(f".{path.name}.{os.getpid()}.{secrets.token_hex(8)}.part")
    created = False
    try:
        _remove_stale_parts(path)  # old ones left by a broken run would take the room that is looked for
        backup.ready(path)
        fd = os.open(part, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        created = True
        with open(fd, "wb") as file:
            for data in backup.write():
                file.write(data)
        os.link(part, path)  # never over a file that is there
    except (backup.Wrong, OSError, sqlite3.Error) as error:
        print(f"The backup was not written: {getattr(error, 'strerror', None) or error}")
        return 1
    finally:
        if created:
            part.unlink(missing_ok=True)
    print(f"Written: {path}\nIt holds your pictures, passwords and keys. Keep it safe.")
    return 0


def _restore(path: Path) -> int:
    from . import backup
    try:
        with path.open("rb") as file:
            found = backup.check(file)
    except (backup.Wrong, OSError) as error:
        print(error)
        return 1
    print(f"A whole backup of {found['made']} with {found['pictures']} pictures.")
    if input("Put it in the place of what is here? Wandbild must be stopped. Type yes: ").strip().lower() != "yes":
        backup.forget()
        print("Nothing was changed.")
        return 1
    backup.accept(found["id"])
    backup.finish()
    print("Restored. Sign in with the password of that time.")
    return 0


def main(arguments: list[str]) -> int:
    command, rest = (arguments[0], arguments[1:]) if arguments else ("run", [])
    if command == "run":
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
        import run
        return run.main()
    if command in ("-h", "--help", "help") or command not in (
            "add", "check", "new-plugin", "new-display", "password", "backup", "restore", "openapi"):
        print(__doc__)
        return 0 if "help" in command or command == "-h" else 2
    if command == "openapi":
        from .app import schema
        print(json.dumps(schema(), indent=2, ensure_ascii=False))
        return 0
    from . import auth, db, library
    if command == "restore" and len(rest) == 1:
        return _restore(Path(rest[0]).expanduser())
    db.migrate()
    library.seed_tags()
    if command == "check":
        return _check()
    if command == "password":
        try:
            auth.set_password(getpass.getpass("New password: "))
        except auth.Refused as error:
            print(error)
            return 1
        print("Saved. Everyone signs in again.")
        return 0
    if len(rest) != 1:
        print(__doc__)
        return 2
    if command.startswith("new-"):
        return _new(command.removeprefix("new-"), rest[0])
    place = Path(rest[0]).expanduser()
    if command == "backup":
        return _backup(place)
    if not place.is_dir():
        print(f"There is no folder {place}.")
        return 1
    new, known, refused = library.add_folder(place)
    print(f"{new} pictures added, {known} already here.", *refused, sep="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
