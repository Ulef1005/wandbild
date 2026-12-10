---
name: wandbild-tv
description: "The screens on Wandbild's TV: build, change or check a TV screen or block from the approved blocks, plug-ins and vault pictures, and get it approved in the app's preview on the picture of the wall. Use on 'new TV screen', 'change the school-morning screen', 'add a block', 'rearrange the TV', 'new layout for the TV', 'check the TV screen', '/wandbild-tv'. Not for the admin app, the logo or the brand (wandbild-design), and not for poster cards (poster-cards)."
user-invocable: true
license: MIT
metadata:
  author: Ulf Weihbold
  version: 1.3.0
  purpose: "Wandbild's TV screens: build them from approved blocks and get them approved on the wall preview"
  provenance: "design-builder skill (App Design Standard), split from wandbild-design on 2026-12-09"
  category: design
  maturity: stable
---

# Wandbild TV screens

This skill builds what the family sees on the TV every morning. It uses the brand of `.claude/skills/wandbild-design/` and Wandbild's approved files in `design/`, and nothing else; it keeps no copies of them. Ulf's expectations for the look are high.

## Rule 1: SUCCESS

Hichert's SUCCESS governs every screen and block: **Say** (one job per block, one message per screen), **Unify**, **Condense**, **Check**, **Express**, **Simplify**, **Structure**. How Wandbild meets each: `design/BRAND.md` § SUCCESS.

## Sources of truth, not copies

| What | Where |
| --- | --- |
| The TV's rules: colours, type sizes, mount, wording | `design/BRAND.md` §§ 3, 4, 6, 8 and 9 |
| Layout: the 3 × 2 places, the wall in the slot's colour | `design/BRAND.md` § 5 |
| Full screens: art only with its mat rule; the school morning's blocks | `design/BRAND.md` § 7, `design/sources/screens/mat.cjs` |
| Blocks and their states | `design/components/` (CO13 to CO24, CO26, CO27), `design/components/blocks.css` |
| Block build | `design/sources/blocks/build.cjs` |
| Approved TV screens | `design/screens/` (surface `tv` in `design/screens/manifest.json`) |
| Screens from blocks, plug-ins | wandbild-private ADR 0003 |
| The picture vault | wandbild-private ADR 0004 |
| Design check | `design/DESIGN-CHECK.md` |

## Rules

- The TV is a picture of 1920 × 1080, in German, read from 3 m and never touched. Nothing is smaller than 36 px, except the museum label.
- **A screen made only of approved blocks needs no approval** (Ulf, 2026-12-09: "No approval for block-only screens"), neither a review round nor a look in the preview.
- **Everything else is approved in the app's preview, on the picture of the wall** (Ulf, 2026-12-09): a new or changed block, and a screen that is not made of blocks, is approved when Ulf has seen it in the app's preview, drawn on a picture of the wall where the TV hangs. No test on the live TV is needed.
- **The wall:** the TV on its wall as the owner set it up, for example white, the TV in a white frame, a low cabinet below it. The frame belongs to the wall picture only; what the TV shows, and CO05's black frame in the app, stay as approved. Until the wall is drawn from a photo of the real one (wandbild-private#51), a plain wall of this kind stands in for it.
- This skill records no exceptions to the approved design. A gap is an issue in the repo.
- Before every commit that touches `design/`: `node design/sources/check.cjs <path to the playwright module>`, then `tests/test_brand.py` and `tests/test_design_screens.py`.

## Changing or adding a TV screen

Ulf wants screens to change fast (wandbild-private ADR 0003). In this order:

1. **Rearrange.** Build the screen from the approved blocks (CO13 to CO20, CO22 to CO24, CO26, CO27) on the 3 × 2 grid. This needs no review round of mock-ups: the blocks are approved.
2. **New data in an old form.** When the data fit a block that exists, only a plug-in is needed. The block stays as it is.
3. **A new block.** Only when no block fits: one job, one size, `design/components/blocks.css`, built in `design/sources/blocks/build.cjs`, with its states as in CO21. It goes through a review round.

A block asks the vault for a word, such as "rain", and for a place, and gets a picture whose card allows both (wandbild-private ADR 0004). Another picture for the same word needs no review. The posters are private: never put one into the repo, an issue or an artifact, not even a private review artifact. Frames and review rounds use public-domain pictures or our own.

## Full screens

The slots and their screens (`design/BRAND.md` § 7); not every one is made of blocks:

- **Art only** fills the whole screen with one artwork. `design/sources/screens/mat.cjs` sets the mat from the picture; nothing is picked by hand. The museum label is the one text under 36 px.
- **School morning** (S6, `design/screens/02-school-morning/`) is made of blocks: Today (CO26) over the picture in its shadow box (CO27, with the 22 px museum label), Mia over Jonas on the right (CO18). No time to leave.
- **Night** is the TV off. Wandbild draws nothing for it.
- **Evening before a school day** (S4, `design/screens/09-evening/`): Tomorrow (CO22) and the bin (CO24) on top, the timetables and a birthday (CO23) below. Bin and birthday only when there is something to say; otherwise approved blocks take their places.
- **Art slots until milestone F** hand back to the TV's own Art Mode (Ulf, 2026-12-09: "TV's own Art Mode (Recommended)"); Wandbild's own art screen comes with wandbild-private#62.
- **In the preview pane**, Art Mode is an empty picture frame that says "Art Mode" (CO03, CO04): never draw an artwork Wandbild does not know. The open room of TV off has no "Showing now" tag.

A full screen that is new or changed is approved in the preview, on the picture of the wall.
