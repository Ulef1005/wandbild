"""Build the app's site: the user docs from docs/ and mkdocs.yml, rendered by Zensical into OUT_DIR/docs/,
the design click-through and the site's own pages.

    python scripts/build_site.py OUT_DIR

The click-through is the list in design/site/files.txt (written by design/sources/site/build.cjs), copied to the
same paths under OUT_DIR. The admin frames (design/screens/<nn>-admin-*/) get design/site/nav.js, which links
their menus. The site's own homepage is scripts/site/home.html, written through scripts/site/nav.py as
OUT_DIR/index.html instead of design/site/start.html; the other scripts/site pages are built beside it, and the
design pages get the same site bar.

One script for both hosts: the maintainer's host builds the internal site from main while the repo is private, and the
optional pages.yml (docs/workflows/) calls it once the repo is public. An app with a landing page or a
demo adds them here and keeps the user docs under docs/ (App Standard, Maintenance § Rules, User docs).
"""
import argparse
import importlib.util
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import markdown
import yaml

ROOT = Path(__file__).resolve().parents[1]
_NAV_SPEC = importlib.util.spec_from_file_location('wandbild_site_nav', ROOT / 'scripts' / 'site' / 'nav.py')
nav = importlib.util.module_from_spec(_NAV_SPEC)
_NAV_SPEC.loader.exec_module(nav)

LIST = 'design/site/files.txt'
START = 'design/site/start.html'
MARKER = '.wandbild-site'
NAV = '<script src="../../site/nav.js"></script>'
SITE_BAR = re.compile(r'<nav\b[^>]*class="sitebar"')
CURRENT = {'design/site/index.html': 'Design', 'design/site/wireframes.html': 'Wireframes'}
SITE_PAGES = (
    ('home.html', 'index.html', 'Wandbild: one app for every screen on your wall',
     'Wandbild composes what each screen shows across the day: a painting in the morning, the children\'s '
     'timetable before school, tomorrow\'s appointments in the evening, family photos at the weekend.', None),
    ('contribute.html', 'contribute/index.html', 'Wandbild: Contribute',
     'How to contribute to Wandbild: pick an issue, build it and open a pull request.', 'Contribute'),
    ('roadmap.html', 'roadmap/index.html', 'Wandbild: Roadmap',
     'The Wandbild roadmap: the admin app, plans and templates, art, plug-ins, and every day on the TV.', 'Roadmap'),
    (None, 'changelog/index.html', 'Wandbild: Changelog',
     "Changes to Wandbild, from the repository's CHANGELOG.md.", 'Changelog'),
    ('about.html', 'about/index.html', 'Wandbild: About',
     "Wandbild started as one family's Samsung Frame TV, which should show more than art without turning into "
     'a dashboard.', 'About'),
    ('impressum.html', 'impressum/index.html', 'Wandbild: Impressum',
     'Legal notice and contact details for Wandbild.', None),
    ('privacy.html', 'privacy/index.html', 'Wandbild: Privacy',
     'Privacy information for the Wandbild site.', None),
    ('404.html', '404.html', 'Wandbild: page not found',
     'There is nothing at this address.', None),
)
SITE_ASSETS = ('design/screens/12-school-morning-wall/readme-hero.png',) + tuple(
    f'design/screens/{folder}/{size}.png'
    for folder in ('13-admin-slot-plan', '14-admin-vault', '15-admin-picture',
                   '16-admin-displays', '17-admin-templates', '18-admin-plugins')
    for size in ('light', 'light-1440', 'dark', 'dark-1440'))
SITE_BAR_CSS = ('scripts/site/bar.css', 'site/bar.css')
SITE_CSS = ('scripts/site/site.css', 'site/site.css')
DEFAULT_BASE = '/wandbild/'
SITE_REQUIRED = (
    'design/fonts/hanken-grotesk-latin-400-normal.woff2',
    'design/fonts/hanken-grotesk-latin-600-normal.woff2',
    'design/fonts/hanken-grotesk-latin-800-normal.woff2',
    'design/logo/lockup.svg',
    'design/logo/lockup-on-dark.svg',
    'design/tokens/tokens.css',
    'design/tokens/wandbild-tokens.css',
)


class SiteError(Exception):
    """files.txt or a site page cannot be built."""


def design_files(root):
    """The paths in files.txt: relative, inside design/, existing, sorted and each once."""
    root = Path(root).resolve()
    design = root / 'design'
    lines = [line.strip() for line in (root / LIST).read_text().splitlines() if line.strip()]
    if lines != sorted(lines):
        raise SiteError(f'{LIST}: the paths are not sorted')
    if len(lines) != len(set(lines)):
        raise SiteError(f'{LIST}: a path is listed twice')
    for line in lines:
        path = (root / line).resolve()
        if Path(line).is_absolute() or not path.is_relative_to(design):
            raise SiteError(f'{LIST}: {line} is outside design/')
        if not path.is_file():
            raise SiteError(f'{LIST}: {line} does not exist')
    for needed in ('design/site/nav.js', 'design/site/index.html'):
        if needed not in lines:
            raise SiteError(f'{LIST}: {needed} is missing')
    return lines


def is_admin_frame(path):
    parts = Path(path).parts
    return path.endswith('.html') and len(parts) == 4 and parts[:2] == ('design', 'screens') and '-admin-' in parts[2]


def _sitebar_page(line, html, required):
    """The page with its one sitebar replaced by the current site bar; None when an optional page has none."""
    count = len(SITE_BAR.findall(html))
    if count != 1:
        if count or required:
            raise SiteError(f'{line}: needs exactly one sitebar')
        return None
    depth = len(Path(line).parts) - 1
    return nav.replace_bar(html, nav.prefix(depth), CURRENT.get(line))


def build_design(root, out):
    """Copy the click-through to the same paths under out, give the design pages the site bar and link the
    admin frames' menus. The site's own index.html is built by build_site_pages."""
    root = Path(root).resolve()
    for line in design_files(root):
        if line == START:
            continue  # not copied: the site's homepage is scripts/site/home.html through nav.page
        target = out / line
        target.parent.mkdir(parents=True, exist_ok=True)
        if is_admin_frame(line):
            html = (root / line).read_text(encoding='utf-8')
            replaced = _sitebar_page(line, html, required=False)
            if replaced is not None:
                html = replaced
            if html.count('</body>') != 1:
                raise SiteError(f'{line}: needs exactly one </body> for nav.js')
            target.write_text(html.replace('</body>', NAV + '</body>'), encoding='utf-8')
        elif Path(line).parent == Path('design/site') and line.endswith('.html'):
            html = (root / line).read_text(encoding='utf-8')
            target.write_text(_sitebar_page(line, html, required=True), encoding='utf-8')
        else:
            shutil.copyfile(root / line, target)


def inject_docs(out):
    """Add the site bar to every built docs page below out/docs; a page that already has one is unchanged."""
    out = Path(out)
    for path in sorted((out / 'docs').rglob('*.html')):
        depth = len(path.relative_to(out).parts) - 1
        html = path.read_text(encoding='utf-8')
        try:
            current = 'Developers' if path.relative_to(out).parts[1:2] == ('developer',) else 'Docs'
            html = nav.inject(html, nav.prefix(depth), current)
        except ValueError as error:
            raise SiteError(f'{path.relative_to(out)}: {error}') from error
        path.write_text(html, encoding='utf-8')


def build_docs(out):
    """Zensical takes its output directory only from the config and keeps it inside the project root,
    so build into a temporary directory in the repo and copy the result out."""
    zensical = Path(sys.executable).with_name('zensical')
    with tempfile.TemporaryDirectory(prefix='.build-site-', dir=ROOT) as tmp:
        config = yaml.safe_load((ROOT / 'mkdocs.yml').read_text())
        config['site_dir'] = str(Path(tmp) / 'site')
        path = ROOT / f'{Path(tmp).name}.yml'
        path.write_text(yaml.safe_dump(config, sort_keys=False, allow_unicode=True))
        try:
            subprocess.run((str(zensical) if zensical.exists() else 'zensical', 'build', '--strict', '--clean',
                            '--config-file', str(path)), check=True)
        finally:
            path.unlink()
        shutil.copytree(Path(tmp) / 'site', out)
        inject_docs(Path(out).resolve().parent)


def site_base():
    """SITE_BASE for the 404 page; unset or empty defaults to the project's GitHub Pages path."""
    base = os.environ.get('SITE_BASE')
    if base is None or base == '':
        return DEFAULT_BASE
    if not (base.startswith('/') and base.endswith('/')):
        raise SiteError(f'SITE_BASE must start and end with "/": got {base!r}')
    return base


def _changelog_body():
    """CHANGELOG.md without its first H1, rendered, with the site's H1 and a link to the file on GitHub."""
    source = ROOT / 'CHANGELOG.md'
    if not source.is_file():
        raise SiteError(f'{source.name} is missing')
    try:
        lines = source.read_text(encoding='utf-8').splitlines()
    except OSError as error:
        raise SiteError(f'{source.name} is missing') from error
    for number, line in enumerate(lines):
        if line.startswith('# '):
            del lines[number]
            break
    return ('<h1>Changelog</h1>\n' + markdown.markdown('\n'.join(lines)) +
            '\n<p><a href="https://github.com/Ulef1005/wandbild/blob/main/CHANGELOG.md">'
            'CHANGELOG.md on GitHub</a></p>')


def build_site_pages(out, base):
    """Write the site's own pages from scripts/site; the 404 page is prefixed with base at every depth."""
    out = Path(out)
    sources = {entry[0]: ROOT / 'scripts' / 'site' / entry[0] for entry in SITE_PAGES if entry[0]}
    needed = [f'scripts/site/{source}' for source, path in sources.items() if not path.is_file()]
    if not (ROOT / 'CHANGELOG.md').is_file():
        needed.append('CHANGELOG.md')
    if needed:
        raise SiteError(f'{", ".join(needed)} is missing')
    for source, target, title, description, current in SITE_PAGES:
        depth = len(Path(target).parts) - 1
        up = base if target == '404.html' else nav.prefix(depth)
        body = _changelog_body() if source is None else sources[source].read_text(encoding='utf-8')
        body = body.replace('{up}', up)
        if source == '404.html':
            body = body.replace('{base}', base)
        path = out / target
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(nav.page(title, description, body, up, current), encoding='utf-8')


def copy_site_assets(out):
    """Copy the screen images the site pages show and both stylesheets; every one must exist in the repo."""
    out = Path(out)
    assets = tuple((name, name) for name in SITE_ASSETS) + (SITE_BAR_CSS, SITE_CSS)
    for source_name, target_name in assets:
        source = ROOT / source_name
        if not source.is_file():
            raise SiteError(f'{source_name} is missing')
        target = out / target_name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)


def check_site_files(out):
    """The fonts, logos and tokens the built pages link to; a missing one names the file."""
    out = Path(out)
    for name in SITE_REQUIRED:
        if not (out / name).is_file():
            raise SiteError(f'{name} is missing')


def is_site(out):
    """An earlier build: the marker this script writes, or (builds before the marker) the docs site's index page."""
    return (out / MARKER).is_file() or ((out / 'docs/index.html').is_file() and not (out / '.git').exists())


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('out', type=Path)
    out = parser.parse_args().out.resolve()
    base = site_base()
    if out.exists() and any(out.iterdir()) and not is_site(out):
        raise SystemExit(f'build_site: {out} is not empty and holds no earlier site build; give an empty or new folder')
    if out.exists():
        shutil.rmtree(out)
    build_docs(out / 'docs')
    build_design(ROOT, out)
    build_site_pages(out, base)
    copy_site_assets(out)
    (out / MARKER).write_text('Built by scripts/build_site.py; the next build replaces this folder.\n', encoding='utf-8')
    check_site_files(out)


if __name__ == '__main__':
    main()
