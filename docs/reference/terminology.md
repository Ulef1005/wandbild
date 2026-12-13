---
audience: user
verified: 0.1
---

# Terminology

The words Wandbild uses in the app, the code, the issues and the docs. Decided on 2026-12-08; vault, card, Art Archive, block, layout file and plug-in added on 2026-12-09, template on 2026-12-13.

## Words

| Word | Meaning | Example |
|---|---|---|
| **Source** | Where content comes from | school morning, drawings, family photos, Art Archive |
| **Screen** | What the TV shows in a slot. Usually one full picture made by Wandbild, built from blocks; two kinds have no Wandbild picture: Art Mode (the TV's own art) and TV off | the school-morning board |
| **Slot** | A named part of the day | Early |
| **Day type** | What kind of day it is for the playlist: a school day when at least one child has school, else a free day | a Saturday is a free day |
| **Child's day** | What kind of day it is for one child: school day, weekend, public holiday, school holidays or school day off, from the Home Assistant calendars | Jonas has a school day off, Mia has school, so the day type is school day |
| **School day off** | A day without school for one child: an all-day entry in the family calendar with Schulfrei or Schulautonom and the child's name | Schulfrei (Jonas) |
| **Playlist** | Which screen shows in which slot, per day type | school day, Early: school-morning board |
| **Occasion** | A special day or trip from the Wandbild calendar | Nikolaus, a birthday, a ski trip |
| **Rotation** | Changing pictures inside one screen | a new artwork every 15 minutes |
| **Page** | A page of the admin app, never a picture on the TV | Settings |
| **Vault** | The private store of pictures, with one card for each picture | the posters and museum prints |
| **Card** | One small file that describes one picture: what it stands for, where it fits on the TV, whether it suits the family | the card of a rain picture |
| **Art Archive** | The source that rotates art from the vault | an artwork every 15 minutes in the Day slot |
| **Block** | One part of a screen with one job, such as the weather or a child's timetable, in a fixed size on the screen's grid | the weather block |
| **Layout file** | A small file that says which blocks a screen has and where they sit on the grid | the school-morning layout |
| **Template** | A small file in `wandbild/templates/` that says where the art and the data sit: the art's share and side, one or two data columns, or a plug-in's area. The plan's cell names the blocks | the art 2/3 left template |
| **Plug-in** | The code that fetches one kind of data and hands it to a block | the timetable plug-in |

## Slots

Every day has the same five slots. A slot belongs to the day it starts on, so the Night from Sunday to Monday is Sunday's. Which screen shows in each slot is the playlist's draft (2026-12-09):

| Slot | Time | School day | Free day |
|---|---|---|---|
| **Early** | 06:00–08:00 | School morning | Art Mode |
| **Day** | 08:00–13:00 | Art Mode | Art Mode |
| **Afternoon** | 13:00–18:00 | Art Mode until F | Art Mode until F |
| **Evening** | 18:00–22:00 | Tomorrow at a glance if the next day is a school day, else Art Mode | the same rule |
| **Night** | 22:00–06:00 | TV off | TV off |

Art Mode is a screen kind with no Wandbild picture: the TV shows its own art, until milestone F.

Which days are school days comes from the calendars in Home Assistant. Public holidays come from the holiday calendar. School holidays (an entry such as "Weihnachtsferien") and school days off come from the family calendar. When there is no calendar data, Monday to Friday count as school days.

## Words to avoid

| Not | Because | Use |
|---|---|---|
| Phase, for a part of the day | it means a milestone | slot |
| View | replaced on 2026-12-08 | screen |
| Channel, for content | replaced on 2026-12-08; it also names a TV channel and the TV's art channel, a network connection | source |
| Schedule | replaced on 2026-12-08 | playlist |
| Time of day, for a named part | replaced on 2026-12-08 | slot |
| Source, for HDMI and the like | it means content here | input |

## Where the old words remain

- The research report and decision records 0001 and 0002 keep the words "view" and "channel" because they were written before this page.
- `docs/ux-concept/screens.json` comes from the app template. There, "screen" means a page of the admin app.
- `design/screens/` holds both: TV screens (surface `tv` in its `manifest.json`, such as TV01 and TV02) and pages of the admin app (surface `web`).
