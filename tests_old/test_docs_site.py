"""The user-docs site renders what the docs are written in and loads nothing from outside (App Standard, Maintenance § Rules, User docs)."""
import shutil
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
FENCE = "# Fence\n\n```json\n{\n  \"a\": 1\n}\n```\n"


def build(tmp_path):
    """Build a copy of mkdocs.yml and docs/ with one extra page holding a fenced block."""
    shutil.copytree(ROOT / "docs", tmp_path / "docs")
    # the code reference (mkdocstrings) imports the app package, so the copy needs it
    shutil.copytree(ROOT / "wandbild", tmp_path / "wandbild", ignore=shutil.ignore_patterns("__pycache__"))
    (tmp_path / "docs/reference/fence.md").write_text(FENCE)
    config = yaml.safe_load((ROOT / "mkdocs.yml").read_text())
    config["site_dir"] = str(tmp_path / "site")
    (tmp_path / "mkdocs.yml").write_text(yaml.safe_dump(config, sort_keys=False))
    zensical = Path(sys.executable).with_name("zensical")
    subprocess.run((str(zensical) if zensical.exists() else "zensical", "build", "--strict", "--clean",
                    "--config-file", str(tmp_path / "mkdocs.yml")), check=True, cwd=tmp_path, capture_output=True)
    return tmp_path / "site"


def test_fenced_code_renders_as_a_block(tmp_path):
    html = (build(tmp_path) / "reference/fence/index.html").read_text()
    assert "<pre" in html, "fenced code rendered inline: mkdocs.yml needs pymdownx.superfences"


def test_site_loads_no_external_fonts(tmp_path):
    site = build(tmp_path)
    for page in site.rglob("*.html"):
        text = page.read_text()
        assert "fonts.googleapis.com" not in text and "fonts.gstatic.com" not in text, page


def test_the_focus_outline_has_fallbacks_for_tokens_the_docs_css_does_not_define():
    css = (ROOT / "docs/assets/docs.css").read_text()
    rule = next(line for line in css.splitlines() if line.startswith(":focus-visible"))
    for use in ("var(--tw-focus-width, 2px)", "var(--tw-focus-color, var(--tw-accent))", "var(--tw-focus-offset, 2px)"):
        assert use in rule, f"{use} missing: a token the CSS never defines would make the whole outline invalid (computed to none)"


def test_the_docs_logos_are_the_design_logos():
    for name in ("lockup.svg", "lockup-on-dark.svg"):
        assert (ROOT / "docs/assets/logo" / name).read_bytes() == (ROOT / "design/logo" / name).read_bytes(), name


def test_the_openapi_file_is_published_with_the_docs(tmp_path):
    """#3: the file the drift test checks reaches the built site, so the docs link to the same bytes."""
    served = build(tmp_path) / "openapi.json"
    assert served.read_bytes() == (ROOT / "docs/openapi.json").read_bytes()
