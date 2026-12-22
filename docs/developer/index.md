---
audience: developer
verified: 0.2
---

# Developers

Wandbild is a Python app that draws web pages and hangs them on displays. Most of what people want to add is one file.

| You want to | Page |
| --- | --- |
| Show new information | [Write a plug-in](plugins.md) |
| Connect a TV or another screen | [Add a display](displays.md) |
| Search another museum | [Add an art source](art-sources.md) |
| Connect a photo service | [Add a place with albums](album-sources.md) |
| Connect a service that names what is on a picture | [Add a service that suggests tags](tagging-services.md) |
| Arrange pictures in a new way | [Add a layout for a collage](layouts.md) |
| Control Wandbild from a program | [Use the API](api.md) |
| Change the app itself | [How it works](how-it-works.md) |

## Set up

You need Python 3.13 or later.

```sh
git clone https://github.com/Ulef1005/wandbild.git
cd wandbild
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m playwright install chromium
APP_STATE=/tmp/wandbild .venv/bin/python -m wandbild
```

`APP_STATE` keeps your experiments apart from a real gallery. Open `http://127.0.0.1:9100`.

The web app has no build step. Edit a file in `web/` and reload the page.

## Run the checks

```sh
APP_VENV=.venv APP_LOCAL_TESTS=1 bash scripts/check.sh
```

Read [CONTRIBUTING.md](https://github.com/Ulef1005/wandbild/blob/main/CONTRIBUTING.md) before you open a pull request.
