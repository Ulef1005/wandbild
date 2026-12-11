<h1>
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="design/logo/lockup-on-dark.svg">
    <img src="design/logo/lockup.svg" alt="Wandbild" height="72">
  </picture>
</h1>

**One app for every screen on your wall that should show more than a black rectangle.** Wandbild composes what each screen shows across the day: a painting in the morning, the children's timetable before school, tomorrow's appointments in the evening, family photos at the weekend. You decide what goes where and when. It runs on your own server, with no cloud of its own.

![A TV on the wall on a school morning: a framed painting on the left, the day's weather, appointments and two timetables on the right](design/screens/12-school-morning-wall/readme-hero.png)

*A proposed design for the school-morning screen, with an invented family (Mia, Jonas and Alex). The painting is public domain.*

> **Early stage, not ready to install yet.** Wandbild already runs every day on the maintainer's Samsung Frame TV, but it is set up from the command line, and much of what this page shows is designed, not built. We are looking for people to build it with us: see [Help build it](#help-build-it).
>
> **Website:** [ulef1005.github.io/wandbild](https://ulef1005.github.io/wandbild/), with the clickable design, the docs and the roadmap.

## Why

A screen on the wall is usually either a picture frame or a dashboard. Art TVs show art, photo frames show photos, and dashboards show the calendar and the weather. Wandbild does all three on the screens you already own. It follows one day plan and picks what is relevant now, so the wall shows the timetables on a school morning and art on a holiday.

## What it does

Each part below is designed, with invented sample data; the screens shown are approved designs. **Today** says what runs now. Every screen, wireframes included, is in the [clickable design demo](https://ulef1005.github.io/wandbild/design/site/index.html).

### Your displays

Every screen in one list: its state, what it shows now, a log of what it showed, and pairing. Each kind of display has an adapter behind one interface, so a new kind of screen is one new adapter. [Milestone 1](https://github.com/Ulef1005/wandbild/milestone/1) brings that interface, the Samsung Frame adapter, the web screen ([#52](https://github.com/Ulef1005/wandbild/issues/52)) and pairing from the admin app. Planned after it: how often each display refreshes and its own or shared art settings ([#60](https://github.com/Ulef1005/wandbild/issues/60)), and turning the screen on and off with a room sensor ([#40](https://github.com/Ulef1005/wandbild/issues/40)).

<img src="design/screens/16-admin-displays/light-1440.png" width="720" alt="The Displays page: four displays on the left, one not reachable; the selected one's picture now, Try now, its log, connection and pairing steps on the right">
<br><sub><b>Designed</b>, not built yet</sub>

**Today:** the Samsung Frame works, paired from the command line. A new kind of screen is one folder; see [Add a display](docs/developer/add-a-display.md). **Next:** a web screen that lets any device with a browser show Wandbild, such as a streaming box, a tablet or an e-paper display ([#52](https://github.com/Ulef1005/wandbild/issues/52)). **Open for you:** a Hisense CanvasTV adapter ([#53](https://github.com/Ulef1005/wandbild/issues/53), a good first issue), and any other screen you own.

### Your schedule

A slot plan per display: Early, Day, Afternoon, Evening and Night, each with its own template and the information it may show. Day types (school day, holidays, free day) come from your calendar, so a holiday looks different from a school morning. A preview shows what any date will look like on each display, and why.

<img src="design/screens/13-admin-slot-plan/light-1440.png" width="720" alt="The slot plan: five coloured slots across the day, a template per slot and day type, and the editor for one slot on the right">
<br><sub><b>Designed</b>, not built yet</sub>

**Today:** the engine follows a plan set up from a file. The editor and the preview are [milestone 2](https://github.com/Ulef1005/wandbild/milestone/2).

### Your layouts

Templates set where art and information sit: art only, or art beside one or two columns of data, from three quarters of the screen down to a third. A plug-in can bring its own design for an area of the screen.

<img src="design/screens/17-admin-templates/light-1440.png" width="720" alt="The template editor: art and data proportions, art left or right, data columns, a custom design area for the weather card, and a preview">
<br><sub><b>Designed</b>, not built yet</sub>

**Today:** fixed layouts. The editor is [milestone 2](https://github.com/Ulef1005/wandbild/milestone/2).

### Your art and photos

Drop in any pictures; an AI model of your choice writes the title, the artist and the tags, and you review only what it was unsure about. Rules pick pictures by tag (season, weather, mood), with pins and a check that nothing repeats too soon. Children's drawings and family photos from Immich are kinds of their own.

<img src="design/screens/14-admin-vault/light-1440.png" width="720" alt="The vault: filters by kind and tag on the left, picture cards with their tags on the right">
<br><sub><b>Designed</b>, not built yet</sub>

**Today:** a picture vault with tagged cards. Import, review and selection rules are [milestone 3](https://github.com/Ulef1005/wandbild/milestone/3).

### Your data sources

Plug-ins bring in the calendar, the weather, school timetables, the waste collection, a Home Assistant dashboard, family photos and anything else with an API. A plug-in is a folder with a config file or a little code; each one has a rule for when it is relevant, so the screen shows the bin only the evening before.

<img src="design/screens/18-admin-plugins/light-1440.png" width="720" alt="The plug-ins page: calendar, weather, timetables, pollen, bin days, birthdays, an energy dashboard and family photos with their last fetch, and the pollen plug-in's settings with a test fetch">
<br><sub><b>Designed</b>, not built yet</sub>

**Today:** calendar, hallway and picture-vault plug-ins, each one folder with a manifest; start from the template in [Add a plug-in](docs/developer/add-a-plugin.md). Plug-ins by config or code are [milestone 4](https://github.com/Ulef1005/wandbild/milestone/4); [milestone 5](https://github.com/Ulef1005/wandbild/milestone/5) is a list of new plug-ins waiting for you.

### Your sensors

Presence wakes a display and turns it off when nobody is there, motion refreshes it, and light sets the brightness (on the Displays page above).

**Today:** none; the display follows the plan only. Wandbild's sensors are [milestone 6](https://github.com/Ulef1005/wandbild/milestone/6).

## Status

| Part | State |
|---|---|
| Engine that renders a screen, sends it to a Frame TV, checks it and tries again | runs every day on the maintainer's TV |
| Calendar and picture-vault plug-ins | run |
| Admin app: sign-in, displays, people, settings, getting started | [milestone 1](https://github.com/Ulef1005/wandbild/milestone/1), being planned |
| Slot plan, templates, preview | [milestone 2](https://github.com/Ulef1005/wandbild/milestone/2) |
| Art import, tagging, review, selection | [milestone 3](https://github.com/Ulef1005/wandbild/milestone/3) |
| Plug-ins by config or code, and many more of them | [milestones 4 and 5](https://github.com/Ulef1005/wandbild/milestones) |
| Every day on the TV: sensors, on and off with the room, steering from the phone | [milestone 6](https://github.com/Ulef1005/wandbild/milestone/6) |
| Display adapters and a web screen for any device with a browser | [#51](https://github.com/Ulef1005/wandbild/issues/51), [#52](https://github.com/Ulef1005/wandbild/issues/52), milestone 1 |
| Hisense CanvasTV adapter | [#53](https://github.com/Ulef1005/wandbild/issues/53), a good first issue |

There is no release yet. Expect breaking changes. The order of the work is the order of the [open milestones](https://github.com/Ulef1005/wandbild/milestones).

## Help build it

Wandbild is built by one person in spare time. With a few more people, it can be useful in many more homes. You do not need a Frame TV to help: most of the work is the admin app, the plug-ins and the templates, and the tests use invented data only.

1. **Pick an issue.** Start with a [`good first issue`](https://github.com/Ulef1005/wandbild/issues?q=is%3Aopen+label%3A%22good+first+issue%22): each one in milestone 5 is a single plug-in (a word of the day, football results, a snow report, ...) with a test and an example config; [how to add a plug-in](docs/developer/add-a-plugin.md) shows how to start. Building with an AI coding assistant is welcome, under the same checks and review: [Build a plug-in with an AI coding assistant](docs/developer/build-a-plugin-with-ai.md) has a prompt to start from. Larger issues labelled [`sliced`](https://github.com/Ulef1005/wandbild/issues?q=is%3Aopen+label%3Asliced) are cut into small steps, each with a check that says when it is done; the admin app's issues get there next.
2. **Say you are on it.** Comment on the issue first, so nobody else builds the same thing.
3. **Build it.** Fork the repo, make a branch, and set up and run the checks as [CONTRIBUTING](CONTRIBUTING.md) describes.
4. **Open a pull request against `main`** that names the issue. The `check` workflow must pass; the maintainer reviews it and merges it with a squash.

**No code needed:** if you own a Frame TV, comment on [#42](https://github.com/Ulef1005/wandbild/issues/42) with its model and year. That issue builds the list of models Wandbild works on, and a report from your TV counts as a contribution.

Questions, or a wall to show? Use [Discussions](https://github.com/Ulef1005/wandbild/discussions): Q&A for "how do I", Show and tell for your screens, Ideas for what Wandbild should do next.

Got an idea, a bug, or a display you would like to see supported? [Open an issue](https://github.com/Ulef1005/wandbild/issues/new/choose). If you want to build something larger, or anything that changes a screen, talk about it in the issue first: screens follow the approved designs in `design/`.

## Contributors

Every merged plug-in, display adapter and display report is credited here, by its author's GitHub handle. The list starts with the first one.

## How it works

A small Python server keeps the plan, the pictures' cards and the plug-ins' data in SQLite. An engine renders each display's screen in a headless browser at the TV's resolution, sends it to the TV, and checks that the TV shows it. The admin app, milestone 1, will be a web app you install on your phone or computer, reachable from your home network only. Wandbild is API-first: the admin app will use the same versioned API as any other caller ([ADR 0011](docs/adr/0011-api-first.md)).

More in the docs: the [runbook](docs/runbook.md), the [data model](docs/data-model.md), the [API contract](docs/contract.md) and the [decision records](docs/adr/README.md).

## Your data

Wandbild runs on your server and has no cloud of its own. It talks only to your displays and to the services you connect: today your calendar (through Home Assistant, an iCal link or CalDAV) and, if you set it up, a Telegram bot for its alerts; later Immich and the AI model you choose for tagging, which receives the pictures you import. It collects nothing about you and sends nothing to its makers.

## Licence

MIT, see [LICENSE](LICENSE). The museum pictures in `design/` are public domain or CC0, as recorded beside them; the font is under its own licence in `design/fonts/`.

Wandbild is not affiliated with Samsung, Hisense or any other maker of displays. The Frame is a trademark of Samsung Electronics Co., Ltd.; other names are the trademarks of their owners.
