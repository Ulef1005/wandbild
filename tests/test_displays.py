"""Display adapters (ADR 0013): discovery, the factory, and capabilities that match the code."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

from wandbild import displays, tv, tv_frame
from wandbild.displays import frame_2022

ROOT = Path(displays.__file__).parent


def real_folders():
    return sorted(path for path in ROOT.iterdir() if path.is_dir() and not path.name.startswith(("_", ".")))


def overrides(adapter: type, name: str) -> bool:
    return getattr(adapter, name) is not getattr(tv.Tv, name)


def mismatches(adapter: type, says) -> list[str]:
    """Where a manifest's capabilities and the adapter's code disagree. Push means all three of `_upload`, `_select`
    and `_delete`: a push display that cannot delete would fill the TV's art store."""
    problems = []
    if says.power != (overrides(adapter, "_screen_on") and overrides(adapter, "_screen_off")):
        problems.append("power")
    if says.read != overrides(adapter, "_read"):
        problems.append("read")
    pushes = [overrides(adapter, name) for name in ("_upload", "_select", "_delete")]
    if (says.delivery == "push") != all(pushes) or (says.delivery == "pull" and any(pushes)):
        problems.append("delivery")
    return problems


@pytest.mark.parametrize("folder", real_folders(), ids=lambda path: path.name)
def test_every_real_display_loads_and_its_capabilities_match_its_code(folder):
    display = displays.load(folder)
    assert mismatches(display.module.Adapter, display.manifest.capabilities) == []


def test_a_push_adapter_without_delete_fails_the_capability_check():
    class NoDelete(frame_2022.Adapter):
        _delete = tv.Tv._delete

    says = displays.load(ROOT / "frame_2022").manifest.capabilities
    assert mismatches(frame_2022.Adapter, says) == []
    assert mismatches(NoDelete, says) == ["delivery"]


def test_the_frame_is_found_under_its_id():
    assert displays.discover()["frame-2022"].module is frame_2022


def test_the_old_module_name_is_the_same_module():
    assert tv_frame is frame_2022 and tv_frame.FrameAdapter2022 is frame_2022.Adapter


def test_python_m_tv_frame_still_runs_the_pairing_command():
    result = subprocess.run([sys.executable, "-m", "wandbild.tv_frame", "--help"], capture_output=True, text=True,
                            timeout=60)
    assert result.returncode == 0 and "pair" in result.stdout


def test_a_broken_display_folder_is_left_out(tmp_path, monkeypatch):
    package = tmp_path / "fakedisplays"
    package.mkdir()
    (package / "__init__.py").write_text("")
    good, bad = package / "good", package / "bad"
    for folder, adapter in ((good, "class Adapter(Tv):\n    pass\n"), (bad, "Adapter = object\n")):
        folder.mkdir()
        (folder / "__init__.py").write_text("from wandbild.tv import Tv\n" + adapter)
        (folder / "display.json").write_text(json.dumps({
            "id": folder.name, "name": folder.name, "version": "0.1.0", "wandbild": ">=0.1", "description": "Fake.",
            "capabilities": {"sizes": ["800x480"], "power": False, "read": False, "delivery": "pull"}}))
    monkeypatch.syspath_prepend(str(tmp_path))
    assert list(displays.discover(package, "fakedisplays")) == ["good"]
