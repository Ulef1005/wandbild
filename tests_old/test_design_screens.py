"""The approved design is a gate (App Design Standard).

- design/screens/manifest.json is valid: each screen has its id, folder, surface (web or tv), sizes, themes, approval date and build state.
- A screen marked "built": true must have a real, unskipped
  test_screen_<id>_matches_frame in tests/test_screens_app.py (parsed with ast; a comment or a string does not count).
- The last test reports how many approved screens the app has built (a fresh app has none: 0 of 0).
"""
import ast
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCREENS = ROOT / "design" / "screens"
MANIFEST = json.loads((SCREENS / "manifest.json").read_text())
KEYS = {"id", "folder", "screen", "state", "surface", "sizes", "themes", "approved", "built"}


def test_the_manifest_is_valid():
    assert set(MANIFEST) == {"app", "artifact", "screens"}
    assert isinstance(MANIFEST["screens"], list)
    ids = [s["id"] for s in MANIFEST["screens"]]
    assert len(ids) == len(set(ids)), "duplicate screen id"
    for screen in MANIFEST["screens"]:
        assert set(screen) == KEYS, screen
        assert re.fullmatch(r"[A-Z]{2}\d\d", screen["id"]), screen["id"]
        if screen["surface"] == "tv":  # a picture on the TV has one size and no dark mode
            assert screen["sizes"] == [1920] and screen["themes"] == ["light"], screen["id"]
        else:
            assert screen["surface"] == "web", screen["id"]
            assert set(screen["themes"]) == {"light", "dark"} and 390 in screen["sizes"], screen["id"]
        assert re.fullmatch(r"\d{4}-\d\d-\d\d", screen["approved"]), screen["id"]
        assert isinstance(screen["built"], bool), screen["id"]
        assert (SCREENS / screen["folder"]).is_dir(), f"{screen['id']}: folder {screen['folder']} is missing"


def comparison_name(screen_id: str) -> str:
    return "test_screen_" + re.sub(r"[^a-z0-9]+", "_", screen_id.lower()).strip("_") + "_matches_frame"


def skipped(function) -> bool:
    """True when a decorator is a skip, skipif or xfail mark."""
    for decorator in function.decorator_list:
        target = decorator.func if isinstance(decorator, ast.Call) else decorator
        if isinstance(target, ast.Attribute) and target.attr in {"skip", "skipif", "xfail"}:
            return True
    return False


def missing_comparisons(manifest: dict, test_file: Path) -> list[str]:
    """Built screens without a real, unskipped test_screen_<id>_matches_frame in test_file (parsed: comments and strings don't count)."""
    built = [s["id"] for s in manifest["screens"] if s["built"]]
    found = set()
    if built and test_file.is_file():
        tree = ast.parse(test_file.read_text())
        found = {n.name for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and not skipped(n)}
    return [screen_id for screen_id in built if comparison_name(screen_id) not in found]


def test_a_built_screen_is_compared_with_the_app():
    """A screen counts as built only with a real test in tests/test_screens_app.py, added with the commit that builds it."""
    assert missing_comparisons(MANIFEST, ROOT / "tests" / "test_screens_app.py") == []


def test_a_comment_a_string_or_a_skipped_test_is_not_a_comparison(tmp_path):
    manifest = {"screens": [{"id": "XX01", "built": True}, {"id": "XX02", "built": True}, {"id": "XX03", "built": True},
                            {"id": "XX04", "built": False}]}
    tests = tmp_path / "test_screens_app.py"
    assert missing_comparisons(manifest, tests) == ["XX01", "XX02", "XX03"]  # no file
    tests.write_text(
        "import pytest\n# def test_screen_xx01_matches_frame(): pass\n"
        "NOTE = 'def test_screen_xx02_matches_frame'\n"
        "@pytest.mark.skip(reason='later')\ndef test_screen_xx02_matches_frame(): pass\n"
        "def test_screen_xx03_matches_frame(): assert True\n")
    assert missing_comparisons(manifest, tests) == ["XX01", "XX02"]


def test_report_the_approved_screens_built(capsys):
    total = len(MANIFEST["screens"])
    pending = [s["id"] for s in MANIFEST["screens"] if not s["built"]]
    with capsys.disabled():
        print(f"\ndesign gate: {total - len(pending)} of {total} approved screens built;"
              f" still to match: {', '.join(pending) or 'none'}")
