"""Manifests (ADR 0013): `plugin.json` in every plug-in folder, `display.json` in every display adapter folder.

The models below are the one definition of both. They check each manifest when Wandbild loads a folder, and they
generate the published JSON schemas in docs/schema/: `python -m wandbild.manifest schema` writes them again (needed
after a pydantic update changes their text; a test says so).

A manifest that does not match raises ManifestError, whose message names the file and the field.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from . import __version__

SCHEMAS = Path(__file__).resolve().parent.parent / "docs" / "schema"
VERSION = r"^\d+\.\d+\.\d+$"
WORKS_WITH = re.compile(r"^(>=|<|==)(\d+(?:\.\d+){0,2})$")
LEGACY_ENV = ("APP_VAULT", "APP_HALLWAY_FILE", "HA_URL", "HA_LONG_LIVED_TOKEN", "IMMICH_API_KEY")  # names from before ADR 0013
SIZES = ("cell", "wide", "full")  # how much of a screen a plug-in's data can fill; the blocks read it from #27 on


class ManifestError(ValueError):
    """A manifest that is missing, not JSON, or does not match its model; the message names the field."""


def _parts(version: str) -> tuple[int, int, int]:
    numbers = [int(part) for part in version.split(".")]
    return tuple((numbers + [0, 0])[:3])  # type: ignore[return-value]


def works_with(spec: str, version: str = __version__) -> bool:
    """Whether `version` is in the range `spec`: comma-separated terms such as ">=0.1,<1.0"."""
    have = _parts(version)
    for term in spec.split(","):
        match = WORKS_WITH.match(term.strip())
        if not match:
            raise ValueError(f"{term.strip()!r} is not a version term such as '>=0.1' or '<1.0'")
        operator, want = match.group(1), _parts(match.group(2))
        if not {">=": have >= want, "<": have < want, "==": have == want}[operator]:
            return False
    return True


class ShowIf(BaseModel):
    """When a setting is shown: another setting's value equals one value, is any of several, or is not one."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    key: str = Field(description="The other setting's key.")
    equals: str | None = None
    any_of: list[str] | None = Field(None, min_length=1)
    not_: str | None = Field(None, alias="not")

    @model_validator(mode="after")
    def _one(self) -> ShowIf:
        if sum(value is not None for value in (self.equals, self.any_of, self.not_)) != 1:
            raise ValueError("show_if needs exactly one of equals, any_of, not")
        return self

    def holds(self, value: str) -> bool:
        if self.equals is not None:
            return value == self.equals
        if self.any_of is not None:
            return value in self.any_of
        return value != self.not_


class Setting(BaseModel):
    """One setting: what the admin form shows, and where its value comes from."""

    model_config = ConfigDict(extra="forbid")

    key: str = Field(pattern=r"^[a-z][a-z0-9_]*$", description="The key `fetch` reads it by.")
    label: str = Field(min_length=1, description="The form's label.")
    help: str = Field("", description="One line under the field.")
    type: Literal["text", "number", "boolean", "choice", "url", "path"] = "text"
    default: str = Field("", description="Used when nothing is set; always a string, as the environment holds.")
    choices: list[str] = Field(default_factory=list, description="The values a `choice` setting allows.")
    secret: bool = Field(False, description="Never shown, and cut from logged errors; comes from the host's secret "
                                            "manager, so it has no default.")
    required: bool = Field(False, description="The folder is not configured until it is set.")
    env: str | None = Field(
        None, description="Only for the names that existed before ADR 0013 (APP_VAULT, APP_HALLWAY_FILE, HA_URL, "
                          "HA_LONG_LIVED_TOKEN); otherwise the name is APP_<ID>_<KEY>.")
    show_if: ShowIf | None = Field(None, description="Shown, and required, only while another setting has this value.")

    @field_validator("env")
    @classmethod
    def _legacy(cls, env: str | None) -> str | None:
        if env is not None and env not in LEGACY_ENV:
            raise ValueError(f"{env!r} is not one of the names from before ADR 0013; leave env out")
        return env

    @model_validator(mode="after")
    def _choices(self) -> Setting:
        if self.secret and self.default:
            raise ValueError("a secret has no default: its value never sits in the repo")
        if self.type == "choice" and not self.choices:
            raise ValueError("a choice setting needs choices")
        if self.type != "choice" and self.choices:
            raise ValueError("only a choice setting has choices")
        if self.choices and self.default and self.default not in self.choices:
            raise ValueError(f"default {self.default!r} is not one of the choices")
        return self


class _Manifest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1)
    version: str = Field(pattern=VERSION, description="The folder's own version, X.Y.Z.")
    wandbild: str = Field(description="The Wandbild versions it works with, such as '>=0.1,<1.0'.")
    description: str = Field(min_length=1)
    author: str | None = Field(None, pattern=r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})$",
                               description="Who wrote it: a GitHub handle, without @.")
    settings: list[Setting] = Field(default_factory=list)

    @field_validator("wandbild")
    @classmethod
    def _range(cls, spec: str) -> str:
        works_with(spec)  # raises on a term it cannot read
        return spec

    @field_validator("settings")
    @classmethod
    def _unique(cls, settings: list[Setting]) -> list[Setting]:
        keys = [setting.key for setting in settings]
        if len(keys) != len(set(keys)):
            raise ValueError("two settings share a key")
        by_key = {setting.key: setting for setting in settings}
        for setting in settings:
            if setting.show_if and (setting.show_if.key == setting.key or setting.show_if.key not in keys):
                raise ValueError(f"show_if of {setting.key!r} names no other setting")
            seen, current = {setting.key}, setting
            while current.show_if:  # a chain may not come back to where it started
                current = by_key[current.show_if.key]
                if current.key in seen:
                    raise ValueError(f"show_if of {setting.key!r} goes round in a circle")
                seen.add(current.key)
        return settings

    def shown(self, setting: Setting, values: dict[str, str]) -> bool:
        """Whether the setting applies, given every setting's value by key: its condition holds, and the setting it
        depends on applies too (a hidden setting's value switches nothing on)."""
        if setting.show_if is None:
            return True
        parent = next(other for other in self.settings if other.key == setting.show_if.key)
        return self.shown(parent, values) and setting.show_if.holds(values.get(parent.key, ""))


class Design(BaseModel):
    """One design a plug-in brings for its data (#27): a file beside plugin.json and the room it needs."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(pattern=r"^[a-z][a-z0-9]{0,23}$", description="The design's name in the store and in a template: no underscore, so the approval's name `DESIGN_OK_<plug-in>_<design>` has one reading.")
    name: str = Field(min_length=1, description="What the admin screen calls it.")
    needs: Literal["cell", "wide", "full"] = Field(description="The room it needs: it fits an area of this size word or a larger one.")
    file: str = Field(pattern=r"^[A-Za-z0-9_][A-Za-z0-9_.-]*(/[A-Za-z0-9_][A-Za-z0-9_.-]*)*$",
                      description="The design file, relative to the plug-in's folder (no .. and no leading slash).")

    @field_validator("file")
    @classmethod
    def _inside(cls, file: str) -> str:
        if ".." in file.split("/"):
            raise ValueError("a design file lies inside the plug-in's folder")
        return file


class PluginManifest(_Manifest):
    """plugin.json: a data source."""

    id: str = Field(pattern=r"^[a-z][a-z0-9_]*$", description="The folder's name, and its name in the store.")
    role: Literal["art"] | None = Field(
        None, description="Only 'art': a source of pictures to import (search and item instead of fetch). It is "
                          "never fetched on an interval, so interval and sizes are waived for it and required "
                          "for every other plug-in.")
    sizes: list[Literal["cell", "wide", "full"]] = Field(default_factory=list, description="What its data can fill.")
    hosts: list[str] = Field(
        default_factory=list,
        description="Hosts it calls: a host name, 'setting:<key>' when a setting holds it, or 'plan' when the "
                    "stored plan does. Declared and checked in review, not enforced (ADR 0013).")
    designs: list[Design] = Field(
        default_factory=list,
        description="Designs it brings for its data. Each is approved once by an Admin; until then its data shows "
                    "as plain text in the standard block.")
    sample: str = Field("sample.json", pattern=r"^[a-z0-9_-]+\.json$",
                        description="The file beside plugin.json with invented data of fetch's shape, so the plug-in "
                                    "can be shown without accounts or keys.")
    interval: int | None = Field(None, gt=0, description="Seconds between fetches; its data counts as old after twice that.")
    timeout: int = Field(60, gt=0, description="Seconds a fetch may take before it counts as hanging.")
    reads: list[Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]*$")]] = Field(
        default_factory=list,
        description="Other plug-ins whose last good data fetch gets read-only, as fetch(settings, now, inputs). "
                    "Declared and checked in review, not enforced (ADR 0013); with outside hosts it needs a "
                    "maintainer review of what it sends.")

    @model_validator(mode="after")
    def _role(self) -> PluginManifest:
        if self.role is None and (not self.sizes or self.interval is None):
            raise ValueError("sizes and interval are required unless role is 'art'")
        if self.role == "art" and (self.reads or self.interval is not None or self.sizes):
            raise ValueError("an art source has no interval, sizes or reads: it is searched, never fetched")
        return self

    @model_validator(mode="after")
    def _designs(self) -> PluginManifest:
        ids = [design.id for design in self.designs]
        if len(set(ids)) != len(ids):
            raise ValueError("designs: two designs share an id")
        if self.designs and self.role == "art":
            raise ValueError("designs: an art source has none")
        for design in self.designs:
            if len(f"DESIGN_OK_{self.id}_{design.id}") > 64:
                raise ValueError(f"designs: {design.id!r} with the plug-in's id is too long for its approval's name (64)")
        return self

    @model_validator(mode="after")
    def _reads(self) -> PluginManifest:
        if self.id in self.reads:
            raise ValueError(f"reads: {self.id!r} cannot read itself")
        if len(set(self.reads)) != len(self.reads):
            raise ValueError("reads: a name is listed twice")
        return self

    @model_validator(mode="after")
    def _hosts(self) -> PluginManifest:
        keys = {setting.key for setting in self.settings}
        for host in self.hosts:
            if host.startswith("setting:") and host.removeprefix("setting:") not in keys:
                raise ValueError(f"host {host!r} names no setting")
            if not (host == "plan" or host.startswith("setting:") or re.fullmatch(r"[a-z0-9.-]+", host)):
                raise ValueError(f"host {host!r} is not a host name, 'setting:<key>' or 'plan'")
        return self

    def env_name(self, setting: Setting) -> str:
        return setting.env or f"APP_{self.id.upper()}_{setting.key.upper()}"


class Capabilities(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sizes: list[str] = Field(min_length=1, description="Picture sizes it takes, 'WIDTHxHEIGHT'.")
    power: bool = Field(description="It can switch the screen on and off.")
    read: bool = Field(description="It can read what the screen shows.")
    delivery: Literal["push", "pull"] = Field(description="push: Wandbild sends the picture; pull: the screen fetches it.")

    @model_validator(mode="after")
    def _push_reads(self) -> "Capabilities":
        if self.delivery == "push" and not self.read:
            raise ValueError("delivery push needs read: without it the state is unknown, so nothing could be checked")
        return self

    @field_validator("sizes")
    @classmethod
    def _sizes(cls, sizes: list[str]) -> list[str]:
        for size in sizes:
            if not re.fullmatch(r"[1-9]\d{2,4}x[1-9]\d{2,4}", size):
                raise ValueError(f"size {size!r} is not WIDTHxHEIGHT")
        return sizes


class DisplayManifest(_Manifest):
    """display.json: a display adapter. Its settings are declared for the settings form; the adapter gets them with
    the admin app (milestone 1), so no display has any yet."""

    id: str = Field(pattern=r"^[a-z][a-z0-9-]*$", description="Stored in tvs.adapter; the folder is the id with _ for -.")
    capabilities: Capabilities


def _read(path: Path, model: type[BaseModel]):
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise ManifestError(f"{path}: missing") from None
    except (OSError, ValueError) as error:
        raise ManifestError(f"{path}: not JSON: {error}") from None
    try:
        return model.model_validate(raw)
    except ValidationError as error:
        first = error.errors()[0]
        field = ".".join(str(part) for part in first["loc"]) or "(top level)"
        raise ManifestError(f"{path}: {field}: {first['msg']}") from None


def plugin(folder: Path) -> PluginManifest:
    """The plug-in folder's checked plugin.json; its id must be the folder's name."""
    manifest = _read(folder / "plugin.json", PluginManifest)
    if manifest.id != folder.name:
        raise ManifestError(f"{folder / 'plugin.json'}: id: {manifest.id!r} is not the folder's name {folder.name!r}")
    return manifest


def display(folder: Path) -> DisplayManifest:
    """The display folder's checked display.json; the folder's name is its id with _ for -."""
    manifest = _read(folder / "display.json", DisplayManifest)
    if manifest.id.replace("-", "_") != folder.name:
        raise ManifestError(f"{folder / 'display.json'}: id: {manifest.id!r} does not match the folder {folder.name!r}")
    return manifest


def schemas() -> dict[str, str]:
    """The published schema files, by name, as their text."""
    return {f"{name}.schema.json": json.dumps(model.model_json_schema(), indent=2, sort_keys=True) + "\n"
            for name, model in (("plugin", PluginManifest), ("display", DisplayManifest))}


def main(argv: list[str]) -> int:
    if argv != ["schema"]:
        print("usage: python -m wandbild.manifest schema", file=sys.stderr)
        return 2
    SCHEMAS.mkdir(exist_ok=True)
    for name, text in schemas().items():
        (SCHEMAS / name).write_text(text, encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
