"""The look of the docs: the app's own colours and title font on Zensical's pages.

    python scripts/docs_theme.py build    write docs/assets/docs.css and copy the fonts and the logo beside it
    python scripts/docs_theme.py check    exit 1 when a committed file differs from what build would write

The colours come from web/app.css (scripts/tokens_base.py), so change them there. Nothing is loaded from another site.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from tokens_base import colours  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "docs/assets"
COPIES = {"wandbild/wall/fonts/bodoni-moda.woff2": "fonts/bodoni-moda.woff2",
          "wandbild/wall/fonts/bodoni-moda-italic.woff2": "fonts/bodoni-moda-italic.woff2",
          "design/logo/mark.svg": "mark.svg"}
RULES = """
[data-md-color-scheme], [data-md-color-scheme][data-md-color-primary] {
  --md-default-bg-color: var(--wall); --md-default-fg-color: var(--ink); --md-default-fg-color--light: var(--soft);
  --md-default-fg-color--lighter: var(--soft); --md-default-fg-color--lightest: var(--line);
  --md-primary-fg-color: var(--wall); --md-primary-bg-color: var(--ink); --md-primary-bg-color--light: var(--soft);
  --md-accent-fg-color: var(--tint); --md-accent-fg-color--transparent: var(--press); --md-accent-bg-color: var(--paper);
  --md-typeset-color: var(--ink); --md-typeset-a-color: var(--tint); --md-typeset-table-color: var(--line);
  --md-code-bg-color: var(--paper); --md-code-fg-color: var(--ink); --md-code-hl-color: var(--press);
  --md-code-hl-comment-color: var(--soft); --md-code-hl-string-color: var(--good-text); --md-code-hl-keyword-color: var(--tint);
  --md-code-hl-function-color: var(--ink); --md-code-hl-number-color: var(--alert); --md-code-hl-constant-color: var(--tint);
  --md-code-hl-name-color: var(--ink); --md-code-hl-operator-color: var(--soft); --md-code-hl-punctuation-color: var(--soft);
  --md-code-hl-special-color: var(--alert); --md-code-hl-variable-color: var(--ink); --md-code-hl-generic-color: var(--soft);
  --md-footer-bg-color: var(--floor); --md-footer-bg-color--dark: var(--floor); --md-footer-fg-color: var(--ink);
  --md-footer-fg-color--light: var(--ink); --md-footer-fg-color--lighter: var(--ink);
  --md-text-font: system-ui; --md-code-font: ui-monospace;
}
body { background: var(--wall); }
.md-header, .md-tabs { background: var(--wall); color: var(--ink); box-shadow: none; backdrop-filter: none; }
.md-tabs { border-bottom: 1px solid var(--line); }
.md-tabs__link { opacity: 1; color: var(--soft); }
.md-tabs__item--active .md-tabs__link { color: var(--ink); font-weight: 600; }
.md-header__title { font: 500 1.05rem/2.4rem "Bodoni Moda", Didot, serif; }
.md-typeset h1, .md-typeset h2 { font-family: "Bodoni Moda", Didot, serif; font-weight: 500; color: var(--ink); letter-spacing: -.01em; }
.md-typeset h1 { font-size: 2.2rem; line-height: 1.08; }
.md-typeset h2 { font-size: 1.45rem; line-height: 1.2; margin-top: 2.2em; }
.md-typeset h3 { font-weight: 600; }
.md-typeset a { text-decoration: underline; text-decoration-thickness: 1px; text-underline-offset: .18em; }
.md-typeset a.headerlink { text-decoration: none; }
.md-typeset :is(pre > code, table:not([class]), .admonition, details) { border: 1px solid var(--line); border-radius: 4px; box-shadow: none; }
.md-typeset table:not([class]) { background: var(--paper); }
.md-typeset :is(.admonition, details) { background: var(--paper); font-size: inherit; }
.md-typeset :is(.admonition-title, summary) { background: none; }
.md-typeset img { border-radius: 3px; box-shadow: 0 1px 2px rgb(0 0 0 / .14), 0 14px 30px -14px rgb(0 0 0 / .4); }
.md-typeset img[src*="-phone-"] { width: 300px; border-radius: 14px; }
:focus-visible { outline: 3px solid var(--tint); outline-offset: 2px; }
"""


def css() -> str:
    out = "/* Written by scripts/docs_theme.py from web/app.css: change the colours there, then run `python scripts/docs_theme.py build`. */\n"
    for style, name in (("normal", "bodoni-moda"), ("italic", "bodoni-moda-italic")):
        out += (f'@font-face {{ font-family: "Bodoni Moda"; font-style: {style}; font-weight: 400 900; font-display: swap; '
                f'src: url("fonts/{name}.woff2") format("woff2"); }}\n')
    for scheme, name in (("light", "default"), ("dark", "slate")):
        known = colours()[scheme]
        known["good-text"] = {"light": "#1f6344", "dark": known["good"]}[scheme]
        out += f'[data-md-color-scheme="{name}"] {{ ' + " ".join(f"--{key}: {value};" for key, value in known.items()) + " }\n"
    return out + RULES


def files() -> dict[Path, bytes]:
    return {ASSETS / "docs.css": css().encode()} | {ASSETS / to: (ROOT / source).read_bytes() for source, to in COPIES.items()}


def main(words: list[str]) -> int:
    if words == ["build"]:
        for path, content in files().items():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
        return 0
    if words == ["check"]:
        old = [str(path.relative_to(ROOT)) for path, content in files().items() if not path.is_file() or path.read_bytes() != content]
        print(f"Out of date: {', '.join(old)}. Run python scripts/docs_theme.py build" if old else "The docs theme is up to date")
        return 1 if old else 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
