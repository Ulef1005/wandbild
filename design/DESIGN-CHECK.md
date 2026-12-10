# Design check

The check in the Definition of Done for any change to Wandbild's UI (App Design Standard). A pull request that touches the UI or `design/` answers each point.

## SUCCESS (Hichert), the governing rules

- [ ] **Say:** each changed screen conveys one message; its title or claim states it; one primary action.
- [ ] **Unify:** the same thing looks and is named the same everywhere; no new variant for an existing meaning.
- [ ] **Condense:** dense without clutter; chrome stays thin.
- [ ] **Check:** visually honest: contrast passes, bars start at zero, shared scales, no number implies more than the data.
- [ ] **Express:** the right control, list, table or chart for the job.
- [ ] **Simplify:** nothing decorative; no shadow (except CO27's shadow box and S7's hanging frame and sign), gradient, icon or label without a job.
- [ ] **Structure:** content in the task's order, on the grid.

## Approval

- [ ] Every screen, component or base asset shown is approved in writing, and the pull request that brings it in quotes that approval; a new or changed one went through a review round first.
- [ ] Every file in `design/` matches its source: `node design/sources/check.cjs <path to the playwright module>`.
- [ ] The rendered app matches each approved frame: the screenshot tests in `scripts/check.sh` are green. A difference is fixed in the app or taken to a review round, never accepted in the test.
- [ ] No gap is recorded as an exception in the skill or the docs. A gap is an issue.

## Content

- [ ] Committed frames and screenshots use synthetic data only: no real personal, health, financial or location data, and no third-party text or images except art in the public domain. Real private content appears only in the private review artifact.
- [ ] Every image has a loading and a failed state (box kept, alt shown); images are never inverted in dark mode; raster sources are at least 3× their displayed width in the app and 2× on the 1920 × 1080 TV page.
- [ ] Third-party names and marks (services, providers, brands) appear only as the owner permits, never altered and never as part of the app's own mark.

## The app's own rules

- [ ] A wall colour is used only for its slot, plum and teal only for the children, and buttons are ink.
- [ ] A picture never touches a wall colour: it hangs in a TV frame or on a cream mount (20 px on the TV). It is never stretched, and on the art screen never cropped to fit.
- [ ] No icon, no shadow (except CO27's shadow box and S7's hanging frame and sign), no round corner. One filled button per page at most.
- [ ] TV: nothing is smaller than 36 px on the 1920 × 1080 page, except the museum label (22 px).
- [ ] TV: a new screen is made of blocks on the 3 × 2 grid, or is a full screen as in [BRAND.md](BRAND.md) § 7. Data reach a block through a plug-in, and pictures come from the vault.
- [ ] TV: every block is checked with the longest content, with old data and with no data (CO21).
- [ ] TV: a new or changed block, and a screen not made of blocks, is approved in the app's preview on the picture of the wall, not on the live TV; a screen made only of approved blocks needs no approval (`.claude/skills/wandbild-tv/`).
- [ ] German on the TV, English in the app, with the words of the terminology.
- [ ] No poster from the vault is in the repo, an issue or a shared or public page. The one exception is a private review artifact (read mode owner) under deviation W10, whose link the owner keeps: check its read mode before publishing. A frame uses public-domain pictures or our own.

## Both themes and every size

- [ ] App: checked in light and dark, the logo included. The TV has one look and one size, 1920 × 1080.
- [ ] App: checked at 390 and 1440, and at 320 and 375 with the longest real content: nothing runs past the right edge.
- [ ] Every text pair passes 4.5:1 (3:1 at 24 px and up).

## Use

- [ ] Every control is a 44 px target with a visible focus ring and a pressed state.
- [ ] Every empty state says what is empty and what still works, with one way out.
