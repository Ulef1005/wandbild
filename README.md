# Wandbild

**One app for every screen on your wall that should show more than a black rectangle.** Wandbild composes what each screen shows across the day: a painting in the morning, the children's timetable before school, tomorrow's appointments in the evening, family photos at the weekend. You decide what goes where and when. It runs on your own server, and your data stays in your house.

![A Samsung Frame TV on a school morning: a framed painting on the left, the day's weather, appointments and two timetables on the right](design/screens/12-school-morning-wall/light-1920.png)

*An approved design for the school-morning screen, with an invented family (Mia, Jonas and Alex). The painting is public domain.*

> **Early stage, not ready to install yet.** Wandbild already runs every day on the maintainer's Samsung Frame TV, but it is set up from the command line, and much of what this page shows is designed, not built. We are looking for people to build it with us: see [Help build it](#help-build-it).

## Why

A screen on the wall is usually either a picture frame or a dashboard. Art TVs show art, photo frames show photos, and dashboards show the calendar and the weather. Wandbild does all three on the screens you already own. It follows one day plan and picks what is relevant now, so the wall shows school things on a school morning, nothing on a holiday, and art the rest of the time.

## What it does

Everything below is designed in wireframes and approved colour screens. The **Today** column says what runs now.

| | What you get | Design | Today |
|---|---|---|---|
| **Your displays** | Every screen in one list, with its state, a log of what it showed and why, pairing, refresh rate, and settings of its own or shared with the others. | [Displays](design/screens/16-admin-displays/light-1440.png) · [wireframe](design/mockups/wf13-displays-1280.png) | Samsung The Frame works, paired from the command line. Other kinds, such as Apple TV and Hisense CanvasTV, are planned as their own display kinds: [help wanted](#help-build-it). |
| **Your schedule** | A slot plan per display (Early, Day, Afternoon, Evening, Night), each slot with its own template, and day types (school day, holidays, free day) read from your calendar. | [Slot plan](design/screens/13-admin-slot-plan/light-1440.png) · [day types](design/mockups/wf07-day-types-1280.png) | The engine follows a plan; the editor is milestone 2. |
| **Your layouts** | Templates: art only, half and half, art beside the day, from a full-screen picture down to a third of the screen. A preview shows what any day will look like on each display. | [Templates](design/mockups/wf03-templates-1280.png) · [preview](design/mockups/wf09-preview-1280.png) | Milestone 2. |
| **Your art and photos** | Import any picture; a tagging model of your choice describes it, and you review only what it could not decide. Rules pick pictures by tag, with pins and a check that nothing repeats too soon. Children's drawings and family photos (from Immich) are kinds of their own. | [Vault](design/screens/14-admin-vault/light-1440.png) · [import](design/mockups/wf15-art-import-1280.png) · [selection rules](design/mockups/wf10-art-selection-1280.png) | A picture vault works; import and review are milestone 3. |
| **Your data sources** | Plug-ins bring in the calendar, the weather, school timetables, the waste collection, Home Assistant and more. Each has a rule for when it is relevant and a design of its own. A plug-in is a folder with a config file or a little code. | [Plug-ins](design/mockups/wf04-data-services-1280.png) · [relevance](design/mockups/wf02-relevance-1280.png) | Calendar and picture-vault plug-ins run; more are milestones 4 and 5. |
| **Your sensors** | Presence wakes a display and turns it off when nobody is there, motion refreshes it, and light sets the brightness. | [Displays › Sensors](design/screens/16-admin-displays/light-1440.png) | Milestone 6. |

All 20 admin wireframes, with what each one decides, are listed in [design/mockups](design/mockups/README.md). The approved colour screens for the TV and the admin app are in [design/screens](design/screens/).

![The slot plan in the admin app: five coloured slots across the day, a template per slot and day type, and the editor for one slot on the right](design/screens/13-admin-slot-plan/light-1440.png)

*The slot plan, an approved design for milestone 2. Sample data.*

## Status

| Part | State |
|---|---|
| Engine that renders a screen, sends it to a Frame TV, checks it and tries again | runs every day on the maintainer's TVs |
| Calendar and picture-vault plug-ins | run |
| Admin app: sign-in, displays, people, settings, getting started | [milestone 1](https://github.com/Ulef1005/wandbild/milestone/1), being planned |
| Slot plan, templates, preview | [milestone 2](https://github.com/Ulef1005/wandbild/milestone/2) |
| Art import, tagging, review, selection | [milestone 3](https://github.com/Ulef1005/wandbild/milestone/3) |
| Plug-ins by config or code, and many more of them | [milestones 4 and 5](https://github.com/Ulef1005/wandbild/milestones) |
| Every day on the TV: sensors, on and off with the room, steering from the phone | [milestone 6](https://github.com/Ulef1005/wandbild/milestone/6) |
| Other display kinds (Apple TV, Hisense CanvasTV, ...) | wanted, no issue yet |

There is no release yet. Expect breaking changes. The order of the work is the order of the [open milestones](https://github.com/Ulef1005/wandbild/milestones).

## Help build it

Wandbild is built by one person in spare time. With a few more people, it can be useful in many more homes. You do not need a Frame TV to help: most of the work is the admin app, the plug-ins and the templates, and the tests use invented data only.

1. **Pick an issue.** Start with a [`good first issue`](https://github.com/Ulef1005/wandbild/issues?q=is%3Aopen+label%3A%22good+first+issue%22): each one in milestone 5 is a single plug-in (a word of the day, football results, a snow report, ...) with a test, an example config and a "How to start" ([how to add a plug-in](docs/developer/add-a-plugin.md)). Larger issues labelled [`sliced`](https://github.com/Ulef1005/wandbild/issues?q=is%3Aopen+label%3Asliced) are cut into small steps, each with a check that says when it is done; the admin app's issues get there next.
2. **Say you are on it.** Comment on the issue first, so nobody else builds the same thing.
3. **Build it.** Fork the repo, make a branch, and set up and run the checks as [CONTRIBUTING](CONTRIBUTING.md) describes.
4. **Open a pull request against `main`** that names the issue. The `check` workflow must pass; the maintainer reviews it and merges it with a squash.

Got an idea, a bug, or a display you would like to see supported? [Open an issue](https://github.com/Ulef1005/wandbild/issues/new/choose). If you want to build something larger, or anything that changes a screen, talk about it in the issue first: screens follow the approved designs in `design/`.

## How it works

A small Python server keeps the plan, the pictures' cards and the plug-ins' data in SQLite. An engine renders each display's screen in a headless browser at the TV's resolution, sends it to the TV, and checks that the TV shows it. The admin app is a web app you install on your phone or computer, reachable from your home network only. All of it is API-first: the admin app uses the same versioned API that any other caller can ([ADR 0011](docs/adr/0011-api-first.md)).

More in the docs: the [runbook](docs/runbook.md), the [data model](docs/data-model.md), the [API contract](docs/contract.md) and the [decision records](docs/adr/README.md).

## Your data

Wandbild runs on your server and has no cloud of its own. It talks to your displays and to the services you connect: your calendar, Home Assistant, Immich, and the tagging model you choose for your pictures, which receives the pictures you import. It collects nothing about you and sends nothing to its makers.

## Licence

MIT, see [LICENSE](LICENSE). The museum pictures in `design/` are public domain or CC0, as recorded beside them; the font is under its own licence in `design/fonts/`.

Wandbild is not affiliated with Samsung, Hisense, Apple or any other maker of displays. The Frame is a trademark of Samsung Electronics Co., Ltd.; other names are the trademarks of their owners.
