"""The design click-through on the public site: scripts/build_site.py copies design/site/files.txt and links the admin frames."""
import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("build_site", ROOT / "scripts/build_site.py")
build_site = importlib.util.module_from_spec(spec)
spec.loader.exec_module(build_site)

FRAME = "design/screens/13-admin-slot-plan/light.html"
NEEDED = ["design/site/index.html", "design/site/nav.js", "design/site/start.html"]


def repo(tmp_path, listed, files=None):
    """A small repo: the needed site files, one admin frame and one other screen, and a files.txt of listed."""
    for name in files if files is not None else NEEDED + [FRAME, "design/screens/01-art-only/light.html"]:
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("<html><body>x</body></html>" if name.endswith(".html") else "x")
    (tmp_path / "design/site").mkdir(parents=True, exist_ok=True)
    (tmp_path / build_site.LIST).write_text("".join(f"{line}\n" for line in listed))
    return tmp_path


def test_the_repo_list_is_valid_and_the_admin_frames_get_the_menu_links(tmp_path):
    out = tmp_path / "site"
    build_site.build_design(ROOT, out)
    listed = build_site.design_files(ROOT)
    assert all((out / line).is_file() for line in listed if line != build_site.START)
    assert not (out / build_site.START).exists()
    frames = [line for line in listed if build_site.is_admin_frame(line)]
    assert len(frames) >= 16, frames  # AD01 to AD04 at four sizes each; later admin screens add more
    assert all(build_site.NAV in (out / line).read_text() for line in frames)
    assert (out / "index.html").read_text() == (ROOT / build_site.START).read_text()


def test_only_admin_frames_get_nav_js(tmp_path):
    root = repo(tmp_path / "r", sorted(NEEDED + [FRAME, "design/screens/01-art-only/light.html"]))
    out = tmp_path / "out"
    build_site.build_design(root, out)
    assert (out / FRAME).read_text() == f"<html><body>x{build_site.NAV}</body></html>"
    assert build_site.NAV not in (out / "design/screens/01-art-only/light.html").read_text()


@pytest.mark.parametrize("listed, message", [
    (sorted(NEEDED)[::-1], "not sorted"),
    (sorted(NEEDED + [NEEDED[0]]), "listed twice"),
    (sorted(NEEDED + ["design/../README.md"]), "outside design/"),
    (sorted(NEEDED + ["design/screens/missing.html"]), "does not exist"),
    (NEEDED[:2], "start.html is missing"),
])
def test_a_bad_list_fails_with_its_reason(tmp_path, listed, message):
    root = repo(tmp_path, listed, NEEDED + ["README.md"])
    with pytest.raises(build_site.SiteError, match=message):
        build_site.design_files(root)


def test_an_absolute_path_fails(tmp_path):
    root = repo(tmp_path, sorted(NEEDED), NEEDED)
    (root / build_site.LIST).write_text("".join(f"{line}\n" for line in sorted(NEEDED + [str(root / NEEDED[0])])))
    with pytest.raises(build_site.SiteError, match="outside design/"):
        build_site.design_files(root)


def test_an_admin_frame_without_one_body_end_fails(tmp_path):
    root = repo(tmp_path / "r", sorted(NEEDED + [FRAME]), NEEDED + [FRAME])
    (root / FRAME).write_text("<html>no end</html>")
    with pytest.raises(build_site.SiteError, match="exactly one </body>"):
        build_site.build_design(root, tmp_path / "out")



def run_main(out):
    import subprocess, sys
    return subprocess.run([sys.executable, str(ROOT / "scripts/build_site.py"), str(out)], capture_output=True, text=True)


def test_a_folder_that_is_no_site_build_is_never_removed(tmp_path):
    (tmp_path / "keep.txt").write_text("x")
    run = run_main(tmp_path)
    assert run.returncode != 0 and "holds no earlier site build" in run.stderr
    assert (tmp_path / "keep.txt").is_file()


def test_every_local_link_on_the_start_page_resolves(tmp_path):
    import re
    out = tmp_path / "site"
    build_site.build_design(ROOT, out)
    (out / "docs").mkdir()  # built by Zensical in the full build
    html = (out / "index.html").read_text()
    links = [u for u in re.findall(r'(?:href|src)="([^"#?]+)', html) if not re.match(r"[a-z]+:", u)]
    assert links
    for link in links:
        assert (out / link).exists(), link
