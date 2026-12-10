# Mock-ups

Wandbild has no black-and-white wireframes. Ulf skipped them on 2026-12-08: "Straight to colour", the answer offered as drawing three to five coloured directions of the preview pane and the school-morning board at once. The design builder otherwise asks for wireframes first (step 2) and for directions only once a proof of concept works (step 3).

The layouts of the pane and the board are therefore approved with the screens (step 6), each quoted in the pull request that brought it in.

## Admin app wireframes (#108)

The admin app's functions were wireframed for #108 on the neutral base only (`../tokens/tokens.css`), black and white, at 390 and 1280, in three rounds and a clickable dummy that Ulf commented on directly. The skip above still holds for the preview pane and the board. Built by `../sources/mockups/build.cjs` (the dummy by `../sources/mockups/dummy/`); the content is invented. The menu groups them in five sections (Plan, Art, Look, Data, Setup).

| Id | Function | Files | Issue |
| --- | --- | --- | --- |
| WF01 | Slot plan: slot names and start times in its first column, per slot and day type the template, its information and the relevant count | `wf01-slot-plan` | #103, #104 |
| WF07 | Day types: the calendar as a standard plug-in (Home Assistant, iCal, CalDAV) with ordered rules | `wf07-day-types` | #103 |
| WF09 | Preview: what each slot of a chosen day builds on each display, and why | `wf09-preview` | #105 |
| WF15 | Art import: upload, the tagging model of your choice writes the cards, the utility flag | `wf15-art-import` | #101 |
| WF05 | Art review: only what the tagging could not decide | `wf05-art-review` | #101 |
| WF17 | Vault: filter by kind and tag, bulk tag, kind and family friendly | `wf17-vault` | new issue |
| WF18 | Picture: the card of one picture, its tags, pin and show now | `wf18-picture` | new issue |
| WF10 | Art selection: ordered rules pick pictures by tag, with exceptions, pins and a 7-day check | `wf10-art-selection` | new issue |
| WF12 | Tags: topics and their tags, the defaults, one colour per topic | `wf12-tags` | new issue |
| WF03 | Template editor: art 100, 3/4, 2/3, 1/2 or 1/3, 1 or 2 data columns, custom design areas | `wf03-templates` | #105 |
| WF08 | Art settings: wall, frame, frame colour, shadow box, museum card per kind | `wf08-art-settings` | new issue |
| WF04 | Plug-ins: every plug-in with its state; standard plug-ins (calendar, Home Assistant dashboard, Immich, ...) with a test fetch | `wf04-data-services` | #102 |
| WF11 | A plug-in's own designs, each shown on the TV after Ulf approves it once | `wf11-service-designs` | new issue |
| WF02 | Relevance: each plug-in's rule, on or off, drag order; what is relevant now | `wf02-relevance` | #104 |
| WF19 | Getting started: the set-up steps | `wf19-start` | new issue |
| WF13 | Displays: each TV with its state and log, pairing, refresh rate, own or shared settings, sensors | `wf13-displays` | new issue |
| WF16 | People: add, change and remove a person, with role Admin or Family | `wf16-people` | new issue |
| WF14 | Settings: the Home Assistant and Claude connections and the secrets | `wf14-settings` | new issue |
| WF20 | Empty and error states of the vault, plug-ins, displays and people | `wf20-states` | all |
| WF21 | Sign-in | `wf21-sign-in` | new issue |

The slot editor of WF06 went into WF01's first column; WF06 is gone.

**The colour screens win.** AD01 to AD04 (`../screens/13-` to `16-`) are approved in colour, and where they differ from a wireframe, the colour screen holds: the menu CO28 (sections from the very left, the logo centred), each information item's source plug-in in the slot editor, vault cards with only the picture, its title and its tags, Kind above the tag filters, and the picture's card fields (mood and warmth are fields of the card, not tags). The other 16 screens get their colour from AD01 to AD04 and BRAND.md when they are built. The default tag topics are WF12's ten; AD01 to AD04 show the eight tag colours on sample topics, and BRAND.md § 3 says how a topic gets its colour.

**Still open:** [ADR 0011](../../docs/adr/0011-api-first.md) (API-first) came after these wireframes. Its screens (Settings › API access, the signed-out, revoked, changed-elsewhere and off-home states, "changed by" lines, one error place per editor) and the admin app's way of signing in come in an addendum round, WF22 onward; until then WF21 Sign-in shows the layout, not the method.

Decided with them: a template saved in the editor counts as approved by Ulf, and the blocks inside it stay the approved designs; carved frames and wall textures wait for a licensed asset pack (a separate issue), so None and Solid come first; the art review moves into the admin app; the test fetch belongs to #102; a plug-in's own design shows on the TV only after Ulf approves it once, until then its data is plain text in the standard block; pictures are picked by tags, and the tag list is the art import's list; there is no crop hint ([ADR 0009](../../docs/adr/0009-no-crop-hint.md)); painting is the kind Artwork, Poster stays a kind, Photo is for family photos from the Immich plug-in and Drawing for the children's drawings, and every other look (illustration, photo, abstract, text, collage, map) is a Style tag.
