"""Build the app's site: the user docs from docs/ and mkdocs.yml, rendered by Zensical into OUT_DIR/docs/, and the design click-through.

    python scripts/build_site.py OUT_DIR

The click-through is the list in design/site/files.txt (written by design/sources/site/build.cjs), copied to the
same paths under OUT_DIR. The admin frames (design/screens/<nn>-admin-*/) get design/site/nav.js, which links
their menus, and design/site/start.html becomes OUT_DIR/index.html (the site's start page, linking the docs).

One script for both hosts: the maintainer's host builds the internal site from main while the repo is private, and the
optional pages.yml (docs/workflows/) calls it once the repo is public. An app with a landing page or a
demo adds them here and keeps the user docs under docs/ (App Standard, Maintenance § Rules, User docs).
"""
import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
LIST = 'design/site/files.txt'
START = 'design/site/start.html'
MARKER = '.wandbild-site'
NAV = '<script src="../../site/nav.js"></script>'


class SiteError(Exception):
    """files.txt names a file the click-through cannot use."""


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
    for needed in (START, 'design/site/nav.js', 'design/site/index.html'):
        if needed not in lines:
            raise SiteError(f'{LIST}: {needed} is missing')
    return lines


def is_admin_frame(path):
    parts = Path(path).parts
    return path.endswith('.html') and len(parts) == 4 and parts[:2] == ('design', 'screens') and '-admin-' in parts[2]


def build_design(root, out):
    """Copy the click-through to the same paths under out, link the admin frames' menus, write the start page."""
    root = Path(root).resolve()
    for line in design_files(root):
        if line == START:
            continue  # published once, as the site's index.html, where its relative links resolve
        target = out / line
        target.parent.mkdir(parents=True, exist_ok=True)
        if is_admin_frame(line):
            html = (root / line).read_text()
            if html.count('</body>') != 1:
                raise SiteError(f'{line}: needs exactly one </body> for nav.js')
            target.write_text(html.replace('</body>', NAV + '</body>'))
        else:
            shutil.copyfile(root / line, target)
    shutil.copyfile(root / START, out / 'index.html')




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


def is_site(out):
    """An earlier build: the marker this script writes, or (builds before the marker) the docs site's index page."""
    return (out / MARKER).is_file() or ((out / 'docs/index.html').is_file() and not (out / '.git').exists())


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('out', type=Path)
    out = parser.parse_args().out.resolve()
    if out.exists() and any(out.iterdir()) and not is_site(out):
        raise SystemExit(f'build_site: {out} is not empty and holds no earlier site build; give an empty or new folder')
    if out.exists():
        shutil.rmtree(out)
    build_docs(out / 'docs')
    build_design(ROOT, out)
    (out / MARKER).write_text('Built by scripts/build_site.py; the next build replaces this folder.\n')


if __name__ == '__main__':
    main()
