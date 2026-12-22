---
audience: developer
verified: 0.2
---

# How it works

Wandbild is one Python process with a SQLite file. Once a minute, and after every change, it works out what each display should show, draws it, and asks the display whether it may hang it.

## From the plan to the wall

1. `plan.py` finds the moment and chooses a picture. It only reads, so the week ahead comes from the same code.
2. `cards.py` runs the plug-ins that are due and keeps their last cards.
3. `render.py` builds an HTML page from the picture, the cards, and the look. Chromium turns it into a JPEG with 3840 × 2160 pixels. The same page always gets the same name, so nothing is drawn twice.
4. `keeper.py` reads the display's status and decides whether to send, wake, sleep, or leave it.
5. `engine.py` runs these steps for every display and stores what happened.

## Modules

| Module | Job |
| --- | --- |
| `kit.py` | Everything an add-on needs, and the loader for add-ons |
| `plan.py` | Moments, special dates, rules, and the choice of a picture |
| `library.py` | Pictures and their tags |
| `albums.py` | Keeps the photos of chosen albums up to date |
| `intake.py` | Reads an uploaded file in a separate process with limits |
| `keeper.py`, `tv.py` | When a display may be touched, and sessions with it |
| `walls.py`, `cards.py`, `look.py` | Stored displays, cards, and looks |
| `render.py`, `wall/` | Draws a wall |
| `engine.py` | The loop |
| `auth.py`, `secrets.py` | The password, the key for programs, and encrypted settings |
| `web.py` | Requests to other servers, with limits |
| `app.py` | The API and the web app's files |

## The web app

`web/` holds plain JavaScript modules with Preact and htm, which are included. There's no build step, no package manager, and no request to another site. `web/app.css` names every color once at the top; the docs and the website take them from there.

## Safety

- The first password can be set only from the home network. After that, every route needs a session or the key.
- Uploaded files are decoded in a child process with a time limit and a memory limit, then written again without their metadata.
- Secret settings are encrypted with a key file that only the app's user can read.
- Add-ons aren't sandboxed. Only someone with access to the server can add one.

Decisions that bind future work are in the [decision records](https://github.com/Ulef1005/wandbild/tree/main/docs/adr).

## Tests

The tests run without a network and without a display. `tests/fake_tv.py` plays a TV that people use, and `tests/conftest.py` blocks every connection to other computers.
