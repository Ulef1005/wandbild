"""One site bar on every page: the site's own pages, the copied design pages and the docs; no script and no external styles."""
import re
from html import escape

GITHUB = 'https://github.com/Ulef1005/wandbild'
LINKS = (('Design', 'design/site/index.html'), ('Wireframes', 'design/site/wireframes.html'),
         ('Docs', 'docs/'), ('Developers', 'docs/developer/'), ('Contribute', 'contribute/'),
         ('Roadmap', 'roadmap/'), ('Changelog', 'changelog/'), ('About', 'about/'))
MARKER = 'data-sitebar'
TOKENS = ('design/tokens/tokens.css', 'design/tokens/wandbild-tokens.css')
BAR_CSS = 'site/bar.css'
SITE_CSS = 'site/site.css'


def prefix(depth):
    """The relative path from a page at `depth` back to the site root."""
    return '../' * depth


def _links(up, current):
    """The bar's one set of links, with the current page marked once."""
    items = []
    for label, target in LINKS:
        mark = ' aria-current="page"' if label == current else ''
        items.append(f'<a href="{up}{target}"{mark}>{escape(label)}</a>')
    items.append(f'<a class="sitebar-gh" href="{GITHUB}">GitHub</a>')
    return ''.join(items)


def bar(up, current=None, dark=True):
    """The sticky bar; `current` is a LINKS label, or None on the homepage."""
    dark_source = (f'<source srcset="{up}design/logo/lockup-on-dark.svg" '
                   'media="(prefers-color-scheme: dark)">') if dark else ''
    links = _links(up, current)
    return (f'<nav class="sitebar" aria-label="Site" {MARKER}>'
            f'<a class="home" href="{up}index.html"><picture>{dark_source}'
            f'<img src="{up}design/logo/lockup.svg" alt="Wandbild, home"></picture></a>'
            f'<div class="sitebar-links">{links}</div>'
            '<details class="sitemenu"><summary>Menu</summary>'
            f'<div class="sitemenu-list">{links}</div></details></nav>')


def footer(up):
    """The approved homepage footer, with the two legal links resolved from `up`."""
    paths = dict(LINKS)

    def items(*labels):
        return ''.join(f'<li><a href="{up}{paths[label]}">{escape(label)}</a></li>' for label in labels)

    return (f'<footer class="footer"><div class="footer-inner">'
            f'<div class="footer-brand"><a href="{up}index.html"><picture>'
            f'<source srcset="{up}design/logo/lockup-on-dark.svg" media="(prefers-color-scheme: dark)">'
            f'<img src="{up}design/logo/lockup.svg" alt="Wandbild"></picture></a>'
            '<p>Free and open source under the MIT licence.</p></div>'
            f'<div class="footer-col"><b>See it</b><ul>{items("Design", "Wireframes", "Docs")}</ul></div>'
            f'<div class="footer-col"><b>Build it</b><ul>'
            f'{items("Developers", "Contribute", "Roadmap", "Changelog")}</ul></div>'
            f'<div class="footer-col"><b>About</b><ul>'
            f'<li><a href="{up}{paths["About"]}">About</a></li>'
            f'<li><a href="{up}impressum/">Impressum</a></li>'
            f'<li><a href="{up}privacy/">Privacy</a></li>'
            f'<li><a href="{GITHUB}">GitHub</a></li></ul></div>'
            '</div></footer>')


def page(title, description, body, up, current=None):
    """A complete site page around `body`, whose {up} placeholder the caller has filled."""
    # The 404 page has an absolute `up`, so even the skip link must start with SITE_BASE.
    skip = f'{up}404.html#main' if up.startswith('/') else '#main'
    return ('<!DOCTYPE html>\n<html lang="en">\n<head>\n'
            '<meta charset="utf-8">\n'
            '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
            f'<title>{escape(title)}</title>\n'
            f'<meta name="description" content="{escape(description)}">\n'
            f'<link rel="stylesheet" href="{up}design/tokens/tokens.css">\n'
            f'<link rel="stylesheet" href="{up}design/tokens/wandbild-tokens.css">\n'
            f'<link rel="stylesheet" href="{up}{BAR_CSS}">\n'
            f'<link rel="stylesheet" href="{up}{SITE_CSS}">\n'
            '</head>\n<body>\n'
            f'<a class="skip" href="{skip}">Skip to content</a>\n'
            f'{bar(up, current)}\n'
            f'<main id="main">{body}</main>\n'
            f'{footer(up)}\n'
            '</body>\n</html>\n')


def _drop_site_css(html, up):
    """Remove a link to the site's own CSS: docs and design pages load the bar's CSS only."""
    def drop(match):
        tag = match.group(0)
        href = re.search(r'\bhref=["\']([^"\']*)["\']', tag)
        path = href.group(1) if href else ''
        if path == up + SITE_CSS or (re.search(r'(?:^|/)site/site\.css$', path)
                                    and 'design/' not in path):
            return ''
        return tag

    return re.sub(r'<link\b[^>]*>', drop, html, flags=re.I)


def inject(html, up, current='Docs'):
    """The built docs page with token links, bar.css and one bar after its <body>; a marked page is unchanged."""
    if MARKER in html:
        return html
    head = re.search(r'</head\s*>', html, flags=re.I)
    body = re.search(r'<body\b[^>]*>', html, flags=re.I)
    if not head or not body or head.start() > body.start():
        raise ValueError('cannot add the site bar: no <head> before <body>')
    html = _drop_site_css(html, up)
    head = re.search(r'</head\s*>', html, flags=re.I)
    body = re.search(r'<body\b[^>]*>', html, flags=re.I)
    links = ''
    for path in TOKENS + (BAR_CSS,):
        href = up + path
        if f'href="{href}"' not in html:
            links += f'<link rel="stylesheet" href="{href}">'
    return (html[:head.start()] + links + html[head.start():body.end()] +
            bar(up, current) + html[body.end():])


def replace_bar(html, up, current):
    """The copied design page with its first sitebar replaced; the caller handles file IO and counting."""
    fresh = bar(up, current)
    html = re.sub(r'<nav\b(?=[^>]*\bclass="sitebar")[^>]*>.*?</nav>', lambda match: fresh,
                  html, count=1, flags=re.I | re.S)
    html = _drop_site_css(html, up)
    head = re.search(r'</head\s*>', html, flags=re.I)
    href = up + BAR_CSS
    if head and f'href="{href}"' not in html:
        html = html[:head.start()] + f'<link rel="stylesheet" href="{href}">' + html[head.start():]
    return html
