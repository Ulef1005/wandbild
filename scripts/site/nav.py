"""The frame of every page of the site: head, bar and footer. No script, and nothing from another site."""
import json
from html import escape

GITHUB = "https://github.com/Ulef1005/wandbild"
LINKS = (("Docs", "docs/"), ("Developers", "docs/developer/"), ("Contribute", "contribute/"), ("GitHub", GITHUB))
MARKER = 'class="sitebar"'


def _link(up, label, target, current=None):
    here = ' aria-current="page"' if label == current else ""
    return f'<a href="{target if target.startswith("https:") else up + target}"{here}>{escape(label)}</a>'


def bar(up, current=None, tag="header"):
    links = "".join(_link(up, label, target, current) for label, target in LINKS)
    return (f'<{tag} {MARKER}><a class="home" href="{up or "./"}"><img src="{up}site/mark.svg" alt="" width="32" height="32">'
            f'Wandbild</a><nav aria-label="Site">{links}</nav></{tag}>')


def footer(up):
    links = "".join(_link(up, *item) for item in (*LINKS, ("Changelog", "changelog/"), ("For AI assistants", "llms.txt"), ("Impressum", "impressum/"), ("Privacy", "privacy/")))
    return f'<footer>{links}<p>Free and open source under the MIT licence.</p></footer>'


def head(title, description, address, up, home=False):
    """The tags search engines and link previews read. `address` is the full address; None keeps a page out of both."""
    out = (f'<title>{escape(title)}</title><meta name="description" content="{escape(description)}">'
           f'<link rel="icon" href="{up}site/mark.svg" type="image/svg+xml">'
           f'<link rel="apple-touch-icon" href="{up}site/icon-180.png">'
           f'<link rel="alternate" type="text/markdown" title="For AI assistants" href="{up}llms.txt">')
    if address is None:
        return out
    root = address if home else address.removesuffix("/").rpartition("/")[0] + "/"  # every other page is one level below
    out += (f'<link rel="canonical" href="{address}"><meta property="og:type" content="website"><meta property="og:site_name" content="Wandbild">'
            f'<meta property="og:title" content="{escape(title)}"><meta property="og:description" content="{escape(description)}">'
            f'<meta property="og:url" content="{address}"><meta property="og:image" content="{root}site/social.jpg">'
            '<meta property="og:image:width" content="1200"><meta property="og:image:height" content="630">'
            '<meta property="og:image:alt" content="A TV on a living room wall shows a snowy painting beside the weather and appointments.">'
            '<meta name="twitter:card" content="summary_large_image">')
    if home:
        out += '<script type="application/ld+json">' + json.dumps({
            "@context": "https://schema.org", "@type": "SoftwareApplication", "name": "Wandbild", "description": description,
            "url": address, "applicationCategory": "MultimediaApplication", "operatingSystem": "Linux, macOS", "isAccessibleForFree": True,
            "license": "https://opensource.org/license/mit", "offers": {"@type": "Offer", "price": "0", "priceCurrency": "EUR"},
            "codeRepository": GITHUB}) + "</script>"
    return out


def page(tags, body, up, current=None, home=False):
    return ('<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">\n'
            f'{tags}\n<link rel="stylesheet" href="{up}site/site.css">\n</head>\n<body>\n<a class="skip" href="#main">Skip to content</a>\n'
            f'{bar(up, current)}\n<main id="main"{"" if home else " class=" + chr(34) + "text" + chr(34)}>\n{body}\n</main>\n{footer(up)}\n</body>\n</html>\n')


def into_docs(html, up, current, tags):
    """A page made by Zensical, with the bar above it."""
    if html.count("</head>") != 1 or html.count("<body") != 1:
        raise ValueError("needs one head and one body")
    html = html.replace("</head>", f'<link rel="stylesheet" href="{up}site/bar.css">{tags}</head>')
    start = html.index(">", html.index("<body")) + 1
    return html[:start] + bar(up, current, "div") + html[start:]
