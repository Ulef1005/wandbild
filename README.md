<h1>
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="design/logo/lockup-on-dark.svg">
    <img src="design/logo/lockup.svg" alt="Wandbild" height="72">
  </picture>
</h1>

**Your home has a museum in it.** Wandbild hangs paintings, your photos and the children's drawings on a Samsung Frame or any screen with a browser, each when it fits. When someone watches TV or switches it off, Wandbild leaves it at that.

![A Samsung Frame above a sideboard shows a woodblock print of a village in the snow beside the date, the weather, three appointments and the paper bin for tomorrow](docs/assets/img/room.webp)

<sub>A real TV in a real living room. The picture on it is drawn by Wandbild and was placed into the photo by script. The appointments are invented.</sub>

[Website](https://ulef1005.github.io/wandbild/) · [First steps](https://ulef1005.github.io/wandbild/docs/tutorials/first-wall/) · [Docs](https://ulef1005.github.io/wandbild/docs/) · [Write a plug-in](https://ulef1005.github.io/wandbild/docs/developer/plugins/) · [Discussions](https://github.com/Ulef1005/wandbild/discussions)

## Try it

With Docker, on a PC, a NAS or a Raspberry Pi:

```sh
curl -O https://raw.githubusercontent.com/Ulef1005/wandbild/main/compose.yaml
docker compose up -d
```

Without Docker, you need Python 3.13 or later and Git:

```sh
git clone https://github.com/Ulef1005/wandbild.git && cd wandbild
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python -m playwright install chromium
APP_HOST=0.0.0.0 .venv/bin/python -m wandbild
```

Open `http://<this computer>:9100` on your phone, choose a password, and select **Open the gallery**. Thirty paintings come with it. For Python on Linux, add `--with-deps` to the third line.

## What it does

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/img/today-desktop-dark.webp">
  <img src="docs/assets/img/today-desktop-light.webp" alt="The Today page: a TV on a gallery wall, and beside it a label with the painting's title, artist and the reason it hangs there">
</picture>

- **Today** shows what hangs now, says why, and lets you choose something else.
- **Day** is a short plan: morning, daytime, evening, night, for a weekday and a free day. Rules hang snow when it snows and birthday pictures on birthdays.
- **Art** takes a hundred pictures at once from your phone. Say once who or what is on them. Keep private ones off the displays that guests see. Search 29 museums for more, or choose albums from Immich.
- **Setup** finds a Samsung Frame in your home network, connects displays, and adds cards: calendar, weather, bins, birthdays, Home Assistant and more.

You need no account and no cloud. Everything is in one folder on your computer, and Wandbild collects nothing about you. It goes online only for what you add yourself: the weather, a museum search, a calendar link, or an online service that suggests tags. That service is off until you connect one, and private pictures stay at home unless you allow it.

## It leaves your TV alone

| The TV | Wandbild |
| --- | --- |
| is in use | sends nothing |
| was switched off by someone | leaves it off |
| was put to rest by Wandbild | wakes it in the morning |
| does not answer | does nothing |

[How that works](https://ulef1005.github.io/wandbild/docs/concepts/leave-it-at-that/)

## One file adds a plug-in

```python
from wandbild.kit import Card, plugin, text

@plugin("hello", "Hello", about="Says hello", settings=[text("name", "Name")], sample={"name": "Mia"})
def hello(settings, home):
    return Card("Hello", text=settings["name"])
```

Drop it into the `plugins` folder and it is in the app, with its form and its preview, without a restart. `python -m wandbild new-plugin "Tide times"` writes one to start from. A display is one class with two methods, [described here](https://ulef1005.github.io/wandbild/docs/developer/displays/).

## Help

- [Report how it works with your Frame](https://github.com/Ulef1005/wandbild/issues/42). It is tested with the 2022 model.
- [Write one of the most wanted plug-ins](https://github.com/Ulef1005/wandbild/issues/93), or [connect a Hisense CanvasTV](https://github.com/Ulef1005/wandbild/issues/53).
- Start with a [good first issue](https://github.com/Ulef1005/wandbild/issues?q=is%3Aissue+is%3Aopen+label%3A%22good+first+issue%22), and read [CONTRIBUTING.md](CONTRIBUTING.md).

Wandbild is young and made by one person in their spare time. It runs every day on a real wall, but details can still change between versions, so [make a backup](https://ulef1005.github.io/wandbild/docs/how-to/backup/) before an update. Bug reports and pull requests are welcome; this repository is the only place for both. Security problems go through [SECURITY.md](SECURITY.md).

## Licence

[MIT](LICENSE). The paintings are CC0 from The Cleveland Museum of Art; [THIRD-PARTY.md](THIRD-PARTY.md) lists everything from others. Wandbild is not affiliated with Samsung, Hisense or any other maker of displays.
