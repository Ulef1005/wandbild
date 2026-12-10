"""Build the app's site: the user docs from docs/ and mkdocs.yml, rendered by Zensical into OUT_DIR/docs/.

    python scripts/build_site.py OUT_DIR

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
REDIRECT = '<!doctype html><meta charset="utf-8"><meta http-equiv="refresh" content="0; url=docs/"><a href="docs/">Documentation</a>\n'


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


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('out', type=Path)
    out = parser.parse_args().out.resolve()
    if out.exists():
        shutil.rmtree(out)
    build_docs(out / 'docs')
    if not (out / 'index.html').exists():
        (out / 'index.html').write_text(REDIRECT)


if __name__ == '__main__':
    main()
