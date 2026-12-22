"""The version sits in one place, the footer after the page (#517, frames 163 and 164)."""
from pathlib import Path

SHELL = (Path(__file__).resolve().parent.parent / "web/app.js").read_text()


def test_the_version_is_in_the_footer_only_and_a_dash_stands_until_the_health_check_answers():
    assert '<footer class="ad-ver muted">Wandbild ${version}</footer>' in SHELL
    assert "<p>Version ${version}</p>" not in SHELL, "the line beside Sync now is gone"
    assert "useState('—')" in SHELL  # the dash until /api/v1/health answers
