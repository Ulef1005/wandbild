"""The public site: scripts/build_site.py copies the design click-through, builds the site's pages and bars the docs."""
import importlib.util
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("build_site", ROOT / "scripts/build_site.py")
build_site = importlib.util.module_from_spec(spec)
spec.loader.exec_module(build_site)

FRAME = "design/screens/13-admin-slot-plan/light.html"
NEEDED = ["design/site/index.html", "design/site/nav.js"]
SITE_PAGES = ("index.html", "contribute/index.html", "roadmap/index.html", "about/index.html",
              "impressum/index.html", "privacy/index.html", "changelog/index.html", "404.html")
DESIGN_CURRENT = {"design/site/index.html": "Design", "design/site/wireframes.html": "Wireframes"}
DOCS_PAGES = ("", "developer", "developer/add-a-plugin", "developer/build-a-plugin-with-ai",
              "developer/add-a-display", "developer/code-reference", "tutorials", "how-to",
              "how-to/preview-the-day", "concepts", "reference", "reference/terminology")
ALLOWED_HOSTS = ("https://github.com/", "https://docs.github.com/")
SITE_SRC = ("home.html", "contribute.html", "roadmap.html", "about.html",
            "impressum.html", "privacy.html", "404.html")


def desktop_row(html):
    """The bar's desktop link row, not the phone menu's copy of the same list."""
    row = re.search(r'<div class="sitebar-links">(.*?)</div>', html, re.S)
    assert row, html
    return row.group(1)


def references(html):
    """Every href/src value, plus each comma-separated srcset candidate URL."""
    urls = re.findall(r'(?:href|src)="([^"]+)"', html)
    for value in re.findall(r'srcset="([^"]+)"', html):
        urls.extend(part.strip().split()[0] for part in value.split(',') if part.strip())
    return urls


def css_urls(css):
    """External URLs in url("…"), url('…') and url(…) of a stylesheet or a <style> block."""
    urls = []
    for value in re.findall(r'url\(\s*([^)]*?)\s*\)', css, re.I):
        url = value.strip().strip("'\"")
        if url.startswith(("http://", "https://", "//")):
            urls.append(url)
    return urls


def repo(tmp_path, listed, files=None):
    """A small repo: the needed site files, one admin frame and one other screen, and a files.txt of listed."""
    for name in files if files is not None else NEEDED + [FRAME, "design/screens/01-art-only/light.html"]:
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        if not name.endswith(".html"):
            path.write_text("x")
        elif name == "design/site/index.html":
            path.write_text('<html><head></head><body><nav class="sitebar" aria-label="Site"></nav></body></html>')
        else:
            path.write_text("<html><body>x</body></html>")
    (tmp_path / "design/site").mkdir(parents=True, exist_ok=True)
    (tmp_path / build_site.LIST).write_text("".join(f"{line}\n" for line in listed))
    return tmp_path


def fake_docs(out):
    """The docs pages the site pages link to, without running Zensical."""
    for name in DOCS_PAGES:
        folder = out / "docs" / name
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "index.html").write_text(
            "<html><head><title>docs</title></head><body><p>docs</p></body></html>")


def build_site_part(out, base="/wandbild/"):
    """The part of the build that does not need Zensical."""
    build_site.build_design(ROOT, out)
    build_site.build_site_pages(out, base)
    build_site.copy_site_assets(out)
    return out


def built_pages(out):
    """The site's own pages and the design/site pages, not the frames, docs or components."""
    return [out / name for name in SITE_PAGES] + sorted((out / "design/site").glob("*.html"))


def test_the_repo_list_is_valid_and_the_admin_frames_get_the_menu_links(tmp_path):
    out = tmp_path / "site"
    build_site.build_design(ROOT, out)
    listed = build_site.design_files(ROOT)
    assert all((out / line).is_file() for line in listed if line != build_site.START)
    assert not (out / build_site.START).exists()
    frames = [line for line in listed if build_site.is_admin_frame(line)]
    assert len(frames) >= 16, frames  # AD01 to AD04 at four sizes each; later admin screens add more
    assert all(build_site.NAV in (out / line).read_text() for line in frames)
    assert not (out / "index.html").exists()  # the homepage comes from build_site_pages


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
    (["design/site/nav.js"], "index.html is missing"),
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


def test_site_pages_are_built_without_zensical_with_one_bar_and_the_current_mark(tmp_path):
    out = tmp_path / "site"
    build_site.build_site_pages(out, "/wandbild/")
    for name in SITE_PAGES:
        assert (out / name).is_file(), name
        html = (out / name).read_text()
        assert html.count('<nav class="sitebar"') == 1, name
        assert html.count('<div class="sitebar-links">') == 1, name
        assert html.count('<details class="sitemenu">') == 1, name
    for name in ("contribute", "roadmap", "about", "changelog"):
        assert desktop_row((out / name / "index.html").read_text()).count('aria-current="page"') == 1, name
    for name in ("index.html", "impressum/index.html", "privacy/index.html", "404.html"):
        assert desktop_row((out / name).read_text()).count('aria-current="page"') == 0, name


def test_the_changelog_is_rendered_below_the_site_h1(tmp_path):
    out = tmp_path / "site"
    build_site.build_site_pages(out, "/wandbild/")
    html = (out / "changelog/index.html").read_text()
    assert "<h1>Changelog</h1>" in html
    assert html.count("<h1>") == 1
    assert 'href="https://github.com/Ulef1005/wandbild/blob/main/CHANGELOG.md"' in html


def test_every_local_link_on_every_site_page_resolves(tmp_path):
    out = build_site_part(tmp_path / "site")
    fake_docs(out)
    base = "/wandbild/"
    for page in built_pages(out):
        assert page.is_file(), page
        for link in references(page.read_text()):
            target = re.split(r"[#?]", link, 1)[0]
            if not target or re.match(r"[a-z][a-z0-9+.-]*:", target, re.I):
                continue
            if target.startswith("/"):
                path = out / (target[len(base):] if target.startswith(base) else target.lstrip("/"))
            else:
                path = page.parent / target
            assert path.exists(), (page, link)


@pytest.mark.parametrize("change", ["zero", "two"])
def test_a_design_page_with_zero_or_two_sitebars_fails_with_its_name(tmp_path, change):
    good = (ROOT / "design/site/index.html").read_text()
    found = re.search(r'<nav\b[^>]*class="sitebar".*?</nav>', good, re.I | re.S)
    assert found
    if change == "zero":
        bad = good[:found.start()] + good[found.end():]
    else:
        bad = good[:found.end()] + found.group(0) + good[found.end():]
    root = repo(tmp_path / change, sorted(NEEDED))
    (root / "design/site/index.html").write_text(bad)
    with pytest.raises(build_site.SiteError, match=re.escape("design/site/index.html")):
        build_site.build_design(root, tmp_path / (change + "-out"))


def test_an_admin_frame_with_a_sitebar_gets_the_bar_and_nav_js(tmp_path):
    root = repo(tmp_path / "r", sorted(NEEDED + [FRAME]))
    (root / FRAME).write_text(
        '<html><head></head><body><nav class="sitebar">old</nav><p>x</p></body></html>')
    out = tmp_path / "out"
    build_site.build_design(root, out)
    html = (out / FRAME).read_text()
    assert html.count('<nav class="sitebar"') == 1
    assert "data-sitebar" in html
    assert "site/bar.css" in html
    assert "site/site.css" not in html
    assert build_site.NAV in html


def test_the_design_pages_have_one_sitebar_and_mark_their_current_page(tmp_path):
    out = tmp_path / "site"
    build_site.build_design(ROOT, out)
    pages = [line for line in build_site.design_files(ROOT)
             if Path(line).parent == Path("design/site") and line.endswith(".html")
             and line != build_site.START]
    assert pages
    for line in pages:
        assert (out / line).read_text().count('<nav class="sitebar"') == 1, line
    for line, label in DESIGN_CURRENT.items():
        bar_html = re.search(r'<nav class="sitebar".*?</nav>', (out / line).read_text(), re.S).group(0)
        row = desktop_row(bar_html)
        assert row.count('aria-current="page"') == 1, line
        marks = re.findall(r'<a href="[^"]*" aria-current="page">([^<]+)</a>', row)
        assert marks == [label], line


def test_no_page_references_http_or_loads_an_external_host(tmp_path):
    out = build_site_part(tmp_path / "site")
    for page in built_pages(out):
        html = page.read_text()
        assert not re.search(r'(?:href|src|srcset)="http://', html), page  # a literal example URL in a design input value is not a request
        for tag in re.findall(r"<(?:a|link|script|img|source)\b[^>]*>", html, re.I):
            for url in references(tag):
                if url.startswith(("http://", "https://", "//")):
                    assert tag.lower().startswith("<a ") and url.startswith(ALLOWED_HOSTS), (page, url)
        for style in re.findall(r"<style\b[^>]*>(.*?)</style>", html, re.I | re.S):
            assert not css_urls(style), (page, css_urls(style))
    for name in ("site/site.css", "site/bar.css"):
        css = (out / name).read_text()
        assert "@import" not in css, name
        assert not css_urls(css), (name, css_urls(css))


def test_site_assets_are_copied_without_zensical(tmp_path):
    out = tmp_path / "site"
    build_site.copy_site_assets(out)
    assert len(build_site.SITE_ASSETS) == 25
    for name in build_site.SITE_ASSETS:
        assert (out / name).is_file(), name
    assert (out / "site/site.css").is_file()
    assert (out / "site/bar.css").is_file()
    assert (out / "site/bar.css").read_text() == (ROOT / "scripts/site/bar.css").read_text()


def test_docs_injection_adds_one_bar_after_the_body_start_and_is_idempotent(tmp_path):
    page = tmp_path / "docs/developer/x/index.html"
    page.parent.mkdir(parents=True)
    page.write_text('<html><head><title>x</title></head><body class="md-body"><p>hi</p></body></html>')
    build_site.inject_docs(tmp_path)
    html = page.read_text()
    assert html.count("data-sitebar") == 1
    body_tag = '<body class="md-body">'
    assert html[html.index(body_tag) + len(body_tag):].startswith('<nav class="sitebar"')
    assert 'href="../../../site/bar.css"' in html[:html.index("</head>")]
    assert "site/site.css" not in html
    build_site.inject_docs(tmp_path)
    assert page.read_text() == html
    assert page.read_text().count("data-sitebar") == 1


@pytest.mark.parametrize("value, base", [("/x/", "/x/"), (None, "/wandbild/"), ("", "/wandbild/")])
def test_the_404_links_use_site_base(tmp_path, monkeypatch, value, base):
    if value is None:
        monkeypatch.delenv("SITE_BASE", raising=False)
    else:
        monkeypatch.setenv("SITE_BASE", value)
    out = tmp_path / "site"
    build_site.build_site_pages(out, build_site.site_base())
    html = (out / "404.html").read_text()
    refs = references(html)
    assert refs
    assert all(ref.startswith(base) or ref.startswith("https://") for ref in refs), (base, refs)
    body = html.split('<main id="main">', 1)[1].split("</main>", 1)[0]
    links = re.findall(r'href="([^"]+)"', body)
    assert links
    assert all(link.startswith(base) for link in links), (base, links)


@pytest.mark.parametrize("value, base", [("/x/", "/x/"), ("/wandbild/", "/wandbild/"),
                                         (None, "/wandbild/"), ("", "/wandbild/")])
def test_site_base_keeps_a_valid_base_and_defaults_when_unset(monkeypatch, value, base):
    if value is None:
        monkeypatch.delenv("SITE_BASE", raising=False)
    else:
        monkeypatch.setenv("SITE_BASE", value)
    assert build_site.site_base() == base


@pytest.mark.parametrize("value", ["x", "/x", "x/"])
def test_a_malformed_site_base_fails_naming_it(monkeypatch, value):
    monkeypatch.setenv("SITE_BASE", value)
    with pytest.raises(build_site.SiteError, match="SITE_BASE") as error:
        build_site.site_base()
    assert repr(value) in str(error.value)


def test_the_site_pages_link_bar_css_before_site_css(tmp_path):
    out = tmp_path / "site"
    build_site.build_site_pages(out, "/wandbild/")
    for name in SITE_PAGES:
        html = (out / name).read_text()
        assert html.index("site/bar.css") < html.index("site/site.css"), name


def test_bar_css_is_scoped_to_the_bar_and_site_css_has_no_bar_rules():
    bar_css = (ROOT / "scripts/site/bar.css").read_text()
    site_css = (ROOT / "scripts/site/site.css").read_text()
    assert ".sitebar" in bar_css and ".sitebar-links" in bar_css and ".sitemenu-list" in bar_css
    assert ".sitebar" not in site_css
    assert "::details-content" not in bar_css + site_css
    for bad in ("html{", "body{", "main{", "img{", "a{", "button{", ":where(",
                ".grid", ".card", ".tag", ".footer", "@font-face"):
        assert bad not in bar_css, bad
    for line in bar_css.splitlines():
        text = line.strip()
        if "{" in text and not text.startswith(("@media", "/*")):
            assert text.startswith(".sitebar"), text
    assert 'body[data-md-color-scheme="slate"]' in bar_css
    assert "@media (prefers-color-scheme: dark)" in bar_css
    assert "@media (min-width:901px)" in bar_css and "@media (max-width:900px)" in bar_css
    assert "44px" in bar_css


def test_the_desktop_row_and_phone_menu_share_the_one_list():
    html = build_site.nav.bar("", "Design")
    assert html.count('<div class="sitebar-links">') == 1
    assert html.count('<details class="sitemenu"><summary>Menu</summary>') == 1
    menu = re.search(r'<div class="sitemenu-list">(.*?)</div>', html, re.S).group(1)
    assert desktop_row(html) == menu
    assert desktop_row(html).count('aria-current="page"') == 1
    assert menu.count('aria-current="page"') == 1
    assert desktop_row(build_site.nav.bar("", None)).count('aria-current="page"') == 0


def test_docs_and_design_pages_load_only_the_bar_css(tmp_path):
    out = build_site_part(tmp_path / "site")
    fake_docs(out)
    build_site.inject_docs(out)
    pages = list((out / "docs").rglob("*.html")) + [out / line for line in build_site.design_files(ROOT)
        if Path(line).parent == Path("design/site") and line.endswith(".html") and line != build_site.START]
    assert pages
    for page in pages:
        html = page.read_text()
        if "data-sitebar" not in html:
            continue
        assert "site/bar.css" in html, page
        assert not re.search(r'href="(?:\.\./)*site/site\.css"', html), page


def test_check_site_files_names_every_missing_required_file(tmp_path):
    assert isinstance(build_site.SITE_REQUIRED, tuple) and len(build_site.SITE_REQUIRED) == 7
    out = tmp_path / "out"
    for name in build_site.SITE_REQUIRED:
        path = out / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("x")
    build_site.check_site_files(out)
    for name in build_site.SITE_REQUIRED:
        path = out / name
        path.unlink()
        with pytest.raises(build_site.SiteError, match=re.escape(name)):
            build_site.check_site_files(out)
        path.write_text("x")


def test_the_copy_step_needs_bar_css(tmp_path, monkeypatch):
    root = tmp_path / "root"
    for name in build_site.SITE_ASSETS + ("scripts/site/site.css",):
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("x")
    monkeypatch.setattr(build_site, "ROOT", root)
    with pytest.raises(build_site.SiteError, match="bar.css"):
        build_site.copy_site_assets(tmp_path / "out")


def test_inject_docs_names_the_broken_page(tmp_path):
    page = tmp_path / "docs/broken/index.html"
    page.parent.mkdir(parents=True)
    page.write_text("<html><body>no head</body></html>")
    with pytest.raises(build_site.SiteError, match=re.escape("docs/broken/index.html")):
        build_site.inject_docs(tmp_path)


def test_a_missing_changelog_names_the_file(tmp_path, monkeypatch):
    root = tmp_path / "root"
    for name in SITE_SRC:
        path = root / "scripts" / "site" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("body")
    monkeypatch.setattr(build_site, "ROOT", root)
    with pytest.raises(build_site.SiteError, match="CHANGELOG.md"):
        build_site.build_site_pages(tmp_path / "out", "/wandbild/")


def test_a_missing_site_page_source_names_the_file(tmp_path, monkeypatch):
    monkeypatch.setattr(build_site, "ROOT", tmp_path / "empty")
    with pytest.raises(build_site.SiteError, match=re.escape("scripts/site/home.html")):
        build_site.build_site_pages(tmp_path / "out", "/wandbild/")


def test_the_phone_menu_rule_is_not_outranked():
    """The hidden-by-default menu rule and the phone rule that shows it use the same selector, so the media query wins (#132)."""
    css = (ROOT / "scripts/site/bar.css").read_text()
    assert "details.sitemenu{display:none" not in css
    assert ".sitebar .sitemenu{display:none" in css and ".sitebar .sitemenu{display:block" in css


def test_docs_pages_mark_docs_or_developers(tmp_path):
    docs = tmp_path / "docs"
    (docs / "developer").mkdir(parents=True)
    page = "<html><head></head><body>x</body></html>"
    (docs / "index.html").write_text(page)
    (docs / "developer" / "index.html").write_text(page)
    build_site.inject_docs(tmp_path)
    assert '>Docs</a>' in (docs / "index.html").read_text().split('aria-current="page"', 1)[1][:200]
    assert '>Developers</a>' in (docs / "developer" / "index.html").read_text().split('aria-current="page"', 1)[1][:200]


def test_the_open_phone_menu_drops_below_the_bar():
    """On phones the open list sits under the sticky bar with its own background, never inside the 60px bar (#132)."""
    css = (ROOT / "scripts/site/bar.css").read_text()
    phone = css.split("@media (max-width:900px) {", 1)[1]
    rule = phone.split(".sitebar .sitemenu[open] > .sitemenu-list{", 1)[1].split("}", 1)[0]
    assert "position:absolute" in rule and "top:100%" in rule
    assert "background:var(--tw-bg)" in rule
