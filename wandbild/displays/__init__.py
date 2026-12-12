"""Display adapters (ADR 0013): one folder per kind of screen under wandbild/displays/.

A display folder holds `display.json` (the manifest: settings and capabilities; checked by wandbild.manifest) and
`__init__.py`, which exports `Adapter`: a subclass of wandbild.tv.Tv, built from the TV's row in the store. The row's
`adapter` names the display by its id. Folders starting with `_` (the template) are never loaded.

Start from wandbild/displays/_template/; docs/developer/add-a-display.md walks through it.
"""
from __future__ import annotations

import importlib
import logging
import pkgutil
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from types import ModuleType

from .. import manifest
from ..tv import Tv, TvError

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Display:
    manifest: manifest.DisplayManifest
    module: ModuleType


def load(folder: Path, package: str = __name__) -> Display:
    """One display folder, strictly: a manifest that does not match, a Wandbild version outside its range, or a
    missing Adapter raises and names what is wrong."""
    checked = manifest.display(folder)
    if not manifest.works_with(checked.wandbild):
        raise manifest.ManifestError(f"{folder / 'display.json'}: wandbild: {checked.wandbild!r} does not include "
                                     f"this Wandbild ({manifest.__version__})")
    module = importlib.import_module(f"{package}.{folder.name}")
    adapter = getattr(module, "Adapter", None)
    if not (isinstance(adapter, type) and issubclass(adapter, Tv)):
        raise ValueError(f"{folder}: no Adapter, a subclass of wandbild.tv.Tv")
    return Display(checked, module)


def discover(folder: Path | None = None, package: str = __name__) -> dict[str, Display]:
    """Every display folder that loads, by id; one that does not is logged and left out."""
    folder = folder or Path(__file__).parent
    found: dict[str, Display] = {}
    for info in pkgutil.iter_modules([str(folder)]):
        if not info.ispkg or info.name.startswith("_"):
            continue
        try:
            display = load(folder / info.name, package)
        except (Exception, SystemExit) as error:  # noqa: BLE001 - one broken display never stops the others
            log.warning("display %s not loaded: %s: %s", info.name, type(error).__name__, error)
            continue
        found[display.manifest.id] = display
    return found


@cache
def _known() -> dict[str, Display]:
    return discover()


def known() -> dict[str, Display]:
    """The displays found at start, by id (found once; a new folder needs a restart)."""
    return _known()


def factory(tv: dict) -> Tv:
    """The adapter for the display the TV's row names (`adapter`); an unknown name is a TvError the engine logs."""
    display = _known().get(tv.get("adapter") or "")
    if display is None:
        raise TvError(f"TV {tv.get('name')}: no adapter {tv.get('adapter')!r} (known: {', '.join(_known())})")
    return display.module.Adapter(tv)
