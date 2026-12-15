# Wandbild brand guide

Wandbild's direction is **Colour rooms**: every slot of the day is a museum room with its own wall colour. Early is ochre, Day is green, Afternoon is terracotta and Evening is navy. In the preview pane the page itself is the timeline: the rooms follow one another in the order of the day, and the room open now is the large one. Ulf picked it from four directions on 2026-12-08: "C. Colour rooms". The pick covers the look and the principle. Exact colour values, type and layouts are approved in the later steps.

This guide follows the App Design Standard's order (P1). Every file it names is approved; each section names its approval by id, and each approval is recorded in the pull request that brought it in, which quotes Ulf's written approval. The rules for building with it are the `wandbild-design` skill (`.claude/skills/wandbild-design/SKILL.md`).

## SUCCESS

Hichert's SUCCESS governs this whole design, not only its charts. How Wandbild meets each rule:

- **Say:** one message per screen. The preview pane says what is on the TV now; School morning says what each child's day holds; Art only says nothing but the artwork. A block has one job.
- **Unify:** a wall colour always means its slot, a person's colour always means that person, and "Showing now" marks only the screen on the TV. The words are those of the [terminology](../docs/reference/terminology.md).
- **Condense:** on the TV the blocks fill the page, with 36 px between them. In the preview pane the rooms are the page. The admin app has one menu, CO28: five sections, the logo in the middle, the section's pages below.
- **Check:** every text pair passes its contrast, the charge bar runs from 0 to 100 %, and old data show the time they are from. No data is said in words, never shown as a zero.
- **Express:** rows for numbers, a list for lessons, a bar for the charge, a picture for the weather. The picture never stands alone: the word beside it says the same.
- **Simplify:** square corners (only a tag is round), no shadows (except CO27's shadow box and S7's hanging frame and sign), no icons on the TV and six in the app, one typeface, one filled button per page at most.
- **Structure:** the order of the day sets the order of the rooms, and a 3 × 2 grid holds the blocks.

Three points stay open:

- **Say, logo:** the mark alone can be mistaken for a box. Where people meet Wandbild for the first time, use the logo with the name.
- **Simplify, child cards and School morning:** the full colour fields compete with the picture. Ulf chose them over calm cream cards.
- **Check, snow (CO17):** there is no source for ski areas yet. The block stays off the TV until there is one.

Approval: T1.

## 1. Logo

**Hanging cords:** a picture hangs from two crossed cords, and the cords are the solid X. Files in [logo/](logo/):

| Ground | Mark | Mark below 24 px | With the name |
| --- | --- | --- | --- |
| Light | `mark.svg` | `mark-small.svg` | `lockup.svg` |
| Dark, the Evening wall and the Day wall | `mark-on-dark.svg` | `mark-small-on-dark.svg` | `lockup-on-dark.svg` |
| The Early wall, and one-colour print | `mark-mono-ink.svg` | `mark-small-mono-ink.svg` | `lockup-mono-ink.svg` |
| The Afternoon wall | `mark-mono-cream.svg` | `mark-small-mono-cream.svg` | `lockup-mono-cream.svg` |

- The Early and Afternoon walls take one colour, because the ochre picture does not stand out there.
- Clear space: a quarter of the mark's width on every side.
- Smallest size: 16 px for the mark, 24 px high with the name.
- The name is Hanken Grotesk 800, −0.02 em, as outlines. It stands on the lower edge of the picture.
- Never rotate or stretch the logo, never separate the cords from the picture, and never put a real picture or another wall colour into the ochre field.

Approval: BA01. SUCCESS: Unify, Express, Simplify. Say stays open (§ SUCCESS).

## 2. App logo

[app-icon/](app-icon/) holds the icons at 120, 152, 167, 180, 192, 512 and 1024 px, a maskable 512, the favicon (`favicon.svg`, `favicon-32.png`) and the start pictures, light and dark, 1170 × 2532. The tile is cream in both themes. `sources/logo/build.cjs` renders them from the same drawing as the logo; they are never copied by hand.

Approval: BA02. SUCCESS: Unify, Condense, Check.

## 3. Colour

`tokens/wandbild-tokens.css` and `tokens/wandbild-tokens.json` hold every value, light and dark; the JSON also holds the contrast of every text pair. `sources/tokens/tokens.cjs` writes both. `tokens/tokens.css` is the pinned base and is never edited.

| Colour | Token | Value | Means |
| --- | --- | --- | --- |
| Ochre | `--wb-early` | #E6AC4F | the slot Early; its text is ink |
| Green | `--wb-day` | #2F6B52 | the slot Day |
| Terracotta | `--wb-afternoon` | #A9503A | the slot Afternoon |
| Navy | `--wb-evening` | #2E3A5C | the slot Evening |
| Black | `--wb-night` | #0C0E16 | the slot Night, TV off; also the TV frame |
| Plum, teal | `--wb-child-1`, `--wb-child-2` | #7A3B57, #1F5C70 | the first and the second child in the samples, on the TV |
| Person colours | `--wb-person-plum` to `--wb-person-stone` | Plum #7A3B57, Raspberry #B52B78, Magenta #A040A8, Violet #5F3DA8, Blue #1D66B5, Turquoise #00788F, Teal #1F5C70, Leaf #4A7A1C, Mustard #8A6200, Brown #6B4428, Stone #6E6862 | the colour a person can have on the TV, picked in People |
| Cream | `--tw-bg`, `--wb-mount` | #FCF7EC | the page in light mode, and the mount around a picture |
| Ink | `--tw-text`, `--tw-accent` | #1E2233 | text, buttons and switches in light mode |
| Red | `--tw-danger` | #A8123A | an error, or deleting |
| Kind tints | `--wb-kind-artwork`, `-poster`, `-photo`, `-drawing` | #F3E4E6, #E4E9F1, #E9E5F2, #E2EFEA | a vault card by its kind, in the admin app; deeper in dark mode |
| Tag colours | `--wb-tag-1` to `--wb-tag-8` | #F5D9A8 to #F1E9D8 | a tag pill (CO29) by its topic, in the admin app; deeper in dark mode |

- A wall colour always means its slot. It is the same in light and dark mode, like paint.
- A person colour is never a wall. Each carries cream text at 4.5:1 or better and stays apart from the walls and from the other person colours. The app always shows it with its name, never the colour alone.
- Buttons and switches are ink, never a wall colour.
- The five default slots keep their walls. A renamed slot keeps its colour; a new slot has none and shows the neutral surface.
- A kind tint and a tag colour carry ink text (cream in dark mode) and are never the only sign: the card names its kind for screen readers, and a tag says its word. They stay pale, away from the walls.
- Tag colours are for the admin app only. They never reach the TV, so the deep dark-mode tags never stand beside a person's colour. A topic picks one of the eight, and two topics may share one. The default topics are those of WF12 (Sports, Seasons, Weather, Occasions, Time of day, Places, Subjects, Moods, Style, Family friendly); a new topic takes the next colour in turn, from 1 again after 8. The topics on AD01 to AD04 are samples.

Approval: BA03, AD01 to AD04 for the kind tints and tag colours. SUCCESS: Unify, Check, Express.

## 4. Type

One typeface, Hanken Grotesk, in 400, 600 and 800, also for numbers. The italic is only for a title on the museum label. Files, licence and SHA-256 are in [fonts/](fonts/).

- **App:** the base scale unchanged: 34, 28, 22, 18, 17, 14 and 12 px. 12 px is the smallest text.
- **TV**, on a 1920 × 1080 page: 250 px for a time that must be seen across the room (CO10), 76 for the date, 68 for a child's name, 40 for text and 36 for a picture's label. Nothing is smaller than 36 px, the limit of Ulf's reading test at about 3 m. The one exception is the museum label on the art screen and the school morning: 22 px, to be read from close up.

Approval: BA04, and S1 for the museum label. SUCCESS: Condense, Structure.

## 5. Layout

Spacing, gutters, safe areas and the 44 px targets are the base's. Corners are square, except a tag pill (CO29), so a tag never looks like a button. There are no shadows; the exceptions are the shadow box of CO27 and the hanging frame and paper sign of the school morning S7, Ulf's choices for the artwork. The TV page is 1920 × 1080. A screen made of blocks has 3 × 2 places of 592 × 486, with 36 px around and between them; a wide block takes two places. The wall between the blocks has the slot's colour. The preview pane stacks its rooms on a phone and sets them side by side on a computer, the open room first.

Approval: BA03, S2, S3, S4, S6, CO13 to CO20, CO22 to CO24, CO26 and CO27. SUCCESS: Simplify.

## 6. Components

[components/](components/) holds CO01 to CO30, each with a preview in light and dark, and their shared `components.css`, `blocks.css` and `admin.css`, which use tokens only (the admin app's TV miniature keeps the white wall and grey bars of the TV).

- A room gives the time first, then the screen, then the slot.
- The tag "Showing now" marks the screen on the TV, and nothing else.
- A picture never touches a wall colour: it hangs in a TV frame or a cream mount.
- A picture that is loading or missing keeps its box and says so.
- A page has one filled button at most.
- On the TV each child has a full field in their own colour, except on the school morning S7, which is black and white.
- Menu (CO28): Plan, Art, Look, Data and Setup start at the very left with a 4 px ink line under the current one; the logo is in the middle, the account on the right; the section's pages sit on a cream band below. Up to 999 px wide the header is one row: the mark without the name, the five sections, and a square box with the first letter of the account. The box opens a panel with the name, the role and Sign out (AD65). The pages stay on the band below, in one row. The header starts right under the phone's safe area, and the app has no title of its own above it. While the server answers well, the header says nothing about it; an answer with an error puts one notice under the menu (AD66), and no answer at all is the offline page.
- Tag pill (CO29): ink text on its topic's colour, fully round. As a filter it shows the count, a chosen one turns ink, and a tag that is a main tag on fewer than 5 pictures has a dashed edge and says Few, with that number when it is not the count ("Fog · 10 · Few: 2 main", "Cycling · 3 · Few"). On a picture's card it has a 44 px remove button. A picture has two kinds of tag: a main tag is filled (Wandbild picks the picture for it), an other tag is outlined with a dot in its topic's colour (seen in the picture, never a reason to pick it). The Picture page names the two groups, the Vault explains them in one line, and pressing a tag offers to move it to the other group.

CO13 to CO20, CO22 to CO24, CO26 and CO27 are the TV blocks that screens are made of; every TV screen is built from blocks:

- A block has one job and one size. Week calendar, joke and weather are wide.
- A picture in a block has 20 px of cream around it. The Monstera and the Mini are painted on the card itself, so the leaves may run off its edge.
- The words always say what the picture says. A missing picture keeps its box and shows its word.
- Timetable: a changed lesson is bold and marked "anders"; a cancelled one is struck through and marked "entfällt". Where start times are missing, the lessons are numbered. A subject too long for its line ends in "…"; the time ("10:55") and the mark always show in full.
- Week calendar: one line per day, at most two entries.

CO21 shows what a block does when its data do not fit the plan:

- **Too much:** seven or eight lessons stand closer together. A day with more than two entries shows the first and counts the rest: "und 3 weitere". A long entry ends in dots.
- **Old data:** the block stays and gets a dark tag with the time the data are from. It sits on the picture when the block has pictures on top, otherwise in the lower right corner.
- **No data:** the block keeps its place and its colour and says what is missing. A day without school is not missing data: it says "Schulfrei".
- Each plug-in sets when its data are old and when they are too old to show.

Not drawn: more than eight lessons. Two equal lessons in a row then become one line.

CO22 to CO24 are the blocks of the evening before a school day:

- **Tomorrow** (wide): "Morgen" and the date on top, then every entry of tomorrow by time, the picture for "Morgen" on the right. More than five entries: "und 2 weitere". Nothing on: "frei".
- **Birthday** and **Bin**: the picture on the left, the word beside it, and one order in a dark tag ("Anrufen", "Heute raus"). They appear only when there is something to say.

CO26 and CO27 are the blocks of the school morning:

- **Today** (wide): Tomorrow's form for today. "Heute" and the date on top, the weather in bold below it, then every entry of today by time, the weather picture on the right. More than four entries: "und 2 weitere". Nothing on: "frei". Old weather: the time it is from, on the picture.
- **Picture** (wide): the artwork in a shadow box, never cropped, its black museum border trimmed by the mat rule, the museum label beside it at its lower edge. The picture is 430 px high, so a landscape picture is about 535 × 430. No picture: the box keeps its place and says "Kein Bild"; the label stays.

Art Mode and TV off in the preview pane (CO03, CO04): Wandbild does not know which artwork the TV shows in its own Art Mode, so the room draws an empty picture frame that says "Art Mode". The open room of TV off has no "Showing now" tag; it says until when the TV is off.

CO25 is the TV status at the top of the app, what the TV does now, read-only:

- A small box, then the state, then since when and when the TV last answered. The box is our picture only for a Wandbild screen; otherwise the empty Art Mode frame, a black TV for off and for normal TV, "Not known" for something else, "No answer" when the TV does not answer.
- The bar is a neutral surface, never a wall colour: it is about the TV, not a slot.
- Not as planned: a third line in red, "Not as planned: the playlist says School morning". Normal TV, and TV off when the playlist says off, are never marked.
- No answer: the bar turns red, gives only the last answer and says the preview still works. No picture is shown as current.
- The three remote buttons sit beside it, in the second-choice style; during normal TV they are greyed out and say "Normal TV is on".

Approval: CO01 to CO30. SUCCESS: Unify, Check, Structure. Check stays open for CO17: there is no source for ski areas yet. Simplify stays open for CO11: the full colour fields compete with the picture. Ulf chose them over calm cream cards.

## 7. Screens

[screens/](screens/) holds every frame with its HTML source; `sources/screens/build.cjs` writes them.

**Art only** (TV, `01-art-only/`): one artwork on the whole screen. `sources/screens/mat.cjs` measures the picture and sets the rest; nothing is picked by hand.

- Mat colour: the hue that stands out most in the picture, toned down.
- Mat brightness: dark for a dark picture, pale for a medium one, deeper for a light one. In the Evening slot it is always dark.
- The picture is as large as the screen allows beside its label and is never cropped to fit. Only the black border and frayed edge of a museum photo are trimmed.
- Museum label: a small cream card to the right, level with the picture's lower edge: artist in bold, title in italics, year, technique. It is dimmer beside a dark picture. A child's drawing gets the same label.

The rule has been tried on seven pictures. A larger test comes with the Art Archive.

**School morning** (TV, `12-school-morning-wall/`, S7): a white wall. The picture takes the left two thirds (1,280 × 1,080) in a frame in its mat colour (the art screen's mat rule), set back like a shadow box and casting a shadow on the wall. An artwork has a small paper sign under it (artist, title, year, technique, 22 px); a poster has none. The right third is Heute (60 px, the date under it), the weather, the day's appointments, then each child in black and white, like the hallway TRMNL: name and when school ends over a 3 px rule, grey times, a black tag for "anders", a boxed and struck-through "entfällt", a black strip for what to bring. The font stays Hanken Grotesk. A full day of eight lessons fits; more are not drawn, as in CO18, and CO18's words stand for a free or unknown day. A missing picture keeps its frame and says "Kein Bild", as CO27 does. Open for the real timetables: a marked row cuts a long subject ("Digitale Grund…"), as in CO18. The frames use invented data and public-domain pictures.

**School morning, S6** (TV, `02-school-morning/`, replaced by S7, kept until wandbild has built S7): four blocks on the morning wall. Today (CO26) on top and the picture (CO27) below it; on the right Mia over Jonas, each a timetable (CO18) with when school ends, the lessons and what to bring. There is no countdown and no time to leave. The frames use invented data and public-domain pictures; the real timetables, calendar and vault posters are seen in the app's preview.

**Block examples** (TV, `08-block-examples/`): three screens made of blocks, for a weekend, an evening and an afternoon. They show how blocks fit together and are not fixed screens.

**Evening before a school day** (TV, `09-evening/`): tomorrow at a glance. Tomorrow and the bin on top, the children's timetables and a birthday below. On an ordinary evening the bin and the birthday give their places to approved blocks. The other evenings are the TV's own Art Mode, and Night is TV off.

**Preview pane** (web app, `03-` to `07-`, `10-` and `11-`): the TV status (CO25) on top, then what the TV shows now and what comes next. The open room is the slot running now. 3 h, 12 h and 24 h set how far ahead it looks. The tag "Showing now" stays only while the TV shows what the playlist says; otherwise (not as planned, normal TV, something else, no answer) the room says until when its slot runs. When the TV does not answer, the bar says so; the pane has no notice of its own.

**Admin app** (web app, `13-` to `34-`, AD01 to AD22): Slot plan, Vault, Picture, Displays, Templates and Plug-ins, the look for the admin app's other screens (the wireframes in [mockups/](mockups/README.md)). The menu CO28 on top. A slot's wall colour marks its row; a template is shown as a small TV with the white wall, the picture in its frame and grey bars for the data. A vault card is tinted by its kind and shows only the picture, its title and its tag pills; the rest is on the picture's own page: its card, and its framing (fit or fill, zoom, focal point, mat width and colour) under a live preview in the display's shape, which stays in view while the controls move. A TV that cannot be reached is red in the list. Milestone 1 adds sign-in by token paste (with not signed in and offline), Getting started, Displays with pairing and a web screen, People with roles, Settings and API access (AD07 to AD22). A value shown once (a token, a screen address) sits in an accent-bordered box with Copy and is never shown again. A Family user sees the same Setup pages read-only, no API access, and Try now as its one button; the menu then says "[name] · Family".

`screens/manifest.json` lists the admin app (AD01 to AD22, `web`), the preview pane (PP01 to PP07, `web`) and the TV screens (TV01 to TV04, `tv`: one size, no dark mode). The block examples are not in it, because they are not fixed screens.

Approval: S1, S2, S3, S4, S5, S6, S7, AD01 to AD22. SUCCESS: Say, Express, Structure. Simplify is met for the school morning S7: the weather picture is gone and the artwork has the screen's left two thirds.

## 8. Icons

The TV has no icons. Where a website would show one, a block shows art: a poster, a print or a painting that stands for the word beside it. The pictures come from the vault, which decides which picture stands for a word, and change often. A picture fits when it is understood small and cropped.

Icons for the web app (CO30): remove, add, done, drag, edit and open. Drawn on 24 px with a 2 px stroke; 24 px alone, 20 px before a word in a button, 18 px beside Done; in the text colour, square ends. With a word, an icon sits before it in a button; alone, it is a 44 px button that gives its name to screen readers. Anything else is a word.

Approval: CO13 to CO20, CO22 to CO24, CO26, CO27, and CO30 for the app. SUCCESS: Express, Simplify.

## 9. Wording

**The TV speaks German, the app speaks English.** Both are short, concrete and in plain words. Capitals as in a sentence, no exclamation marks, no emoji.

On the TV:

- A word or a number, not a sentence: "aus um 12:15", "Turnsachen", "Mini lädt nicht".
- An order only where somebody must act: "Gießen". Otherwise the state: "Passt".
- A change is named: "anders", "entfällt". A day without entries says "frei", a day without school "Schulfrei".
- Times as 7:28, dates as "Do 10." or "Donnerstag, 10. Dezember", temperatures as "−4° bis 1°", and a space before every unit: 52 %, 12 km/h, 8 mm.
- Old data: "Stand 18:00", and for an earlier day "Stand Di". Without data: "Keine Daten", "Kein Stundenplan". A failed fetch with no good data shows its line: "Keine Verbindung", "Zugang abgelehnt", "Zu viele Abrufe", "Dienst gestört", and "Abruf fehlgeschlagen" for any other failure. Over old good data no error line shows, only "Stand".
- The TV never shows an error message, a code or the name of a service. What went wrong is said in the app.

In the app:

- The words of the [terminology](../docs/reference/terminology.md): source, screen, slot, day type, playlist, occasion, rotation, page.
- A button says what happens: "Show now", "Try again", "Delete".
- An error says what is wrong and what still works: "The TV does not answer. The preview still works." Red marks it, and the words carry it.
- An empty state says what is empty and what is shown instead: "No drawings yet. The afternoon shows family photos until then."
- Times as 08:00, dates as "Wednesday, 9 December", on a phone "Wed, 9 Dec".

Approval: T1; the texts quoted here are in the approved components and screens. SUCCESS: Say, Unify, Simplify.

## 10. Data and charts

One form is approved: the Mini's charge bar. It runs from 0 to 100 %, in ink on cream, with the number above it. Other data are numbers in rows with their unit.

Approval: CO20. SUCCESS: Check, Express.

## 11. Approvals

Every approval is recorded in the pull request that brought it in, which quotes Ulf's written approval. The ids name them: a CO id is a folder in [components/](components/); an AD, PP or TV id is an entry in [screens/manifest.json](screens/manifest.json); a BA id is a base asset (§ 1 to § 5) and an S id a TV screen as § 8 defines it. This guide holds no approval of its own.

Derived, not approved on their own:
- The dark values and the dark previews, from the approved light ones.
- The preview-pane frames PP01 to PP07 showing the S6 school morning in their open room; the dark preview pane and its views (PP02 to PP05), the dark PP06 and PP07 and the dark CO25; the Thursday board in the 24 h view.
- The dark CO21, the weights 400 and 600 on the documentation pages, the system monospace for their code, the long joke, and the timetable with numbers instead of times.
- The pictures in the blocks are samples: the vault decides which picture stands for a word, so another picture for the same word needs no approval.
- The admin screens AD01 to AD03 were approved with the owner's own pictures in a private review (AD04 was redrawn for milestone 1 and approved again on 2026-12-11 with sample data; AD03 got its framing for #21 on 2026-12-14), which never come into the repo; the frames here carry the same layout with public-domain pictures, invented titles, tags and counts, and a documentation address (192.0.2.60).

Not confirmed: the Mini's colour and the side of its charging port are a guess.
