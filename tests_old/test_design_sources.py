"""Every approved file comes out of its source again (design/sources/check.cjs). Needs node and the playwright module;
WANDBILD_PLAYWRIGHT names its folder when node cannot find it by itself. CI has neither and skips this test."""
import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def playwright() -> str | None:
    if not shutil.which("node"):
        return None
    if path := os.environ.get("WANDBILD_PLAYWRIGHT"):
        return path
    found = subprocess.run(["node", "-p", "require('path').dirname(require.resolve('playwright/package.json'))"],
                           capture_output=True, text=True, cwd=ROOT)
    return found.stdout.strip() if found.returncode == 0 else None


@pytest.mark.skipif(not playwright(), reason="node with Playwright is not installed")
def test_every_approved_file_matches_its_source():
    run = subprocess.run(["node", "design/sources/check.cjs", playwright()], cwd=ROOT, capture_output=True, text=True, timeout=600)
    assert run.returncode == 0, run.stdout + run.stderr
