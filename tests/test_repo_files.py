"""The repo files every app ships (App Standard, Repo & checks and Issues, roadmap & decisions)."""
import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]

COMMUNITY = ["LICENSE", "CONTRIBUTING.md", "SECURITY.md", "CODE_OF_CONDUCT.md", "CHANGELOG.md", "README.md"]
GITHUB = [
    ".github/workflows/check.yml",
    ".github/dependabot.yml",
    ".github/labels.json",
    ".github/ISSUE_TEMPLATE/bug.md",
    ".github/ISSUE_TEMPLATE/enhancement.md",
]
OPTIONAL_WORKFLOWS = ["docs/workflows/docker.yml", "docs/workflows/pages.yml", "docs/workflows/README.md"]
USER_DOCS = ["mkdocs.yml", "scripts/build_site.py", "scripts/check_docs.py", "docs/index.md", "docs/tutorials/index.md",
             "docs/how-to/index.md", "docs/concepts/index.md", "docs/reference/index.md"]
STATUS_LABELS = {"needs-triage", "needs-info", "possible-duplicate", "triaged", "candidate", "approved",
                 "sliced", "in-progress", "to-verify"}
TYPE_LABELS = {"bug", "enhancement", "question", "documentation"}
PINNED_USES = re.compile(r"^\s*-?\s*uses:\s*([\w.-]+/[\w.-]+)@([0-9a-f]{40})\s*(#.*)?$")
ANY_USES = re.compile(r"^\s*-?\s*uses:")


@pytest.mark.parametrize("name", COMMUNITY + GITHUB + OPTIONAL_WORKFLOWS + USER_DOCS + ["scripts/github-setup.sh"])
def test_file_exists(name):
    assert (ROOT / name).is_file(), name


def test_github_setup_is_executable():
    assert (ROOT / "scripts/github-setup.sh").stat().st_mode & 0o111


def test_labels_json():
    labels = json.loads((ROOT / ".github/labels.json").read_text())
    names = [row["name"] for row in labels]
    assert len(names) == len(set(names)), "duplicate label"
    for row in labels:
        assert set(row) == {"name", "color", "description"}, row
        assert re.fullmatch(r"[0-9a-fA-F]{6}", row["color"]), row
        assert row["description"], row
    assert STATUS_LABELS <= set(names)
    assert TYPE_LABELS <= set(names)
    assert "ui-design" in names
    # decisions are made in a session; the issue whose work waits carries this label (no decision issues)
    assert "waiting-on-ulf" in names and "decision" not in names


@pytest.mark.parametrize("name", [".github/workflows/check.yml", ".github/workflows/pages.yml", "docs/workflows/docker.yml", "docs/workflows/pages.yml"])
def test_workflow_shape_and_pins(name):
    text = (ROOT / name).read_text()
    lines = text.splitlines()
    assert any(line.startswith("name:") for line in lines), name
    assert any(line.startswith("on:") for line in lines), name
    assert any(line.startswith("jobs:") for line in lines), name
    assert any(line.startswith("permissions:") for line in lines), f"{name}: top-level permissions missing"
    assert "contents: read" in text, f"{name}: top-level permissions must be read-only"
    uses = [line for line in lines if ANY_USES.match(line)]
    assert uses, f"{name}: no actions used"
    for line in uses:
        assert PINNED_USES.match(line), f"{name}: action not pinned by commit SHA: {line.strip()}"


def test_check_workflow_runs_the_gate():
    text = (ROOT / ".github/workflows/check.yml").read_text()
    assert "scripts/check.sh" in text
    assert "python-version" in text
    # gitleaks-action reads the pull request's commits; without this every pull request fails with a 403
    assert "pull-requests: read" in text


def test_issue_templates_set_type_and_triage_labels():
    for name, label in (("bug.md", "bug"), ("enhancement.md", "enhancement")):
        front = (ROOT / ".github/ISSUE_TEMPLATE" / name).read_text().split("---")[1]
        assert label in front and "needs-triage" in front, name


def test_license_names_a_holder_placeholder_or_year():
    text = (ROOT / "LICENSE").read_text()
    assert "MIT License" in text
    assert re.search(r"Copyright \(c\) (2026|\d{4})", text)
