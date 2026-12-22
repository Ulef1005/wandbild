---
name: wandbild-design
description: "How Wandbild looks and speaks: the app, the wall, the website and the logo. Use on 'change a Wandbild screen', 'new page in the Wandbild app', 'restyle Wandbild', 'Wandbild logo', 'change the wall', 'check the Wandbild design', '/wandbild-design'."
user-invocable: true
license: MIT
metadata:
  author: Ulf Weihbold
  version: 2.0.0
  purpose: "Build and check every surface of Wandbild from one brand guide"
  provenance: "design-builder skill (App Design Standard)"
  category: design
  maturity: stable
---

# Wandbild design

Read `design/BRAND.md` first. It holds the idea (a good museum), the logo, the type and the rules. This page only says where things are and how to check them.

## Where things are

| What | Where |
| --- | --- |
| Colours, light and dark | the top of `web/app.css`; nowhere else |
| The app | `web/`: `today.js`, `day.js`, `art.js`, `setup.js`, shared parts in `ui.js` |
| The wall | `wandbild/render.py` and `wandbild/wall/` |
| Icons | `wandbild/icons.py` |
| Logo | `web/brand/mark.svg`, made into icons by `scripts/make_brand.py`; lockups in `design/logo/` |
| Website | `scripts/site/`, built by `scripts/build_site.py` |
| Docs theme | `scripts/docs_theme.py build` after a change of a colour |

## Before you add something

1. Which of the four places does it belong to? There is no fifth.
2. Can a default make the setting unnecessary?
3. Does the sentence on the screen say what happens, in words a visitor understands? The words are in `docs/reference/terminology.md`.

## Check it

1. `python scripts/screenshots.py <page>` takes the page in light and dark, on a phone and a desktop. Look at every picture.
2. `python scripts/tokens_base.py check` for the contrast and `python scripts/docs_theme.py check` for the docs.
3. `python -m pytest tests/test_browser.py` goes through the app at 320 pixels.
4. Use the page with the keyboard alone, and with reduced motion.

Hichert's SUCCESS rules apply to every screen: one message, the same thing always named the same, nothing decorative that carries no meaning.
