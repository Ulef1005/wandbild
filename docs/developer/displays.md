---
audience: developer
verified: 0.2
---

# Add a display

A display adapter is one Python file with one class. Only two methods are needed: `status` says what the display is doing, and `show` sends a picture. Wandbild does the rest, and it never disturbs a display that's in use.

## Start with one that works

```sh
.venv/bin/python -m wandbild new-display "Hallway frame"
```

The command writes `hallway_frame.py` into the `displays` folder of the data folder. In the app, open **Setup**, **Displays**, **Add**, and it's there.

## The whole contract

```python
import urllib.request

from wandbild.kit import Display, InUse, Off, On, display, text


@display("hallway-frame", "Hallway frame", about="A picture frame with a small web server",
         settings=[text("address", "Address", help="For example 192.168.1.20")])
class HallwayFrame(Display):
    def status(self):
        with urllib.request.urlopen(f"http://{self.settings['address']}/state", timeout=10) as answer:
            state = answer.read()
        return {b"art": On(), b"film": InUse}.get(state, Off)

    def show(self, jpeg):
        url = f"http://{self.settings['address']}/picture"
        urllib.request.urlopen(urllib.request.Request(url, data=jpeg, method="PUT"), timeout=60).close()
```

## Be honest in `status`

Wandbild asks for the status before every action. The answer decides everything:

| Return | When | Wandbild |
| --- | --- | --- |
| `On()` | The display shows art or waits for it | May send a picture |
| `On("id")` | The same, and the display can say which picture it shows | Also notices when someone chose another one |
| `InUse` | Someone watches or plays something | Sends nothing |
| `Off` | The display is dark | Leaves it off, unless Wandbild put it to sleep |
| `Unknown` | You can't tell | Does nothing |

When in doubt, return `Unknown`. A network error counts as `Unknown`, so you don't have to catch it. [Leave it at that](../concepts/leave-it-at-that.md) describes the behavior from the user's side.

## Optional parts

| Part | Use it when |
| --- | --- |
| `wake(self)` and `sleep(self)` | The display can be switched. Leave both out when it can't. |
| `pair=function` in `@display` | The display asks for permission on its own screen. Wandbild calls `function(settings, number, folder, step)`; call `step(1)`, `step(2)` to report progress. |
| `find=function` in `@display` | The display can be found in the home network. Wandbild calls `function(home)` when someone adds a display of this kind, and lists what it returns. |
| `light(self)` and `set_light(self, key, value)` | The display's brightness can be set. `light` returns `{"brightness": 0 to 10, "tone": -5 to 5}`, where 5 is the warmest; leave out what the display doesn't have. `set_light` gets one of the two keys and its new value. |
| `pulls=True` in `@display` | The display fetches the picture itself, like a web screen. |
| `drops = (50, 120)` | The display goes dark by itself after a new picture. The numbers are seconds: Wandbild switches it back on in that time. |
| `self.folder` | You need to keep a file, such as a pairing token. Include `self.number` in its name. |

### Find the display in the network

`find` returns a `Found` for each device: its name, a line about it, and the settings that reach it. Someone picks one, and Wandbild fills in the form.

```python
import json

from wandbild.kit import Found


def find(home):
    found = []
    for address in home.nearby("urn:example-com:device:PictureFrame:1"):
        about = json.loads(home.get(f"http://{address}:8080/about", timeout=3, tries=1))
        if about.get("type") == "picture-frame":
            found.append(Found(about["name"], "A picture frame", {"address": address}))
    return found
```

`home.nearby` asks for one or more SSDP device types and returns addresses. Any device in the network can answer, so the example reads the device's own description before it believes the answer. The function must only look: don't pair, and don't change a device. When it fails or finds nothing, people type the address.

`show` gets a JPEG with 3840 × 2160 pixels. Make it smaller if your display needs that; Pillow is installed.

Raise `DisplayError("…")` when a command fails. Wandbild shows the display as not answering and tries again later.

## Test it without the display

```python
from pathlib import Path

from wandbild.kit import On

display = HallwayFrame({"address": "127.0.0.1:8000"}, 1, Path("/tmp"))
assert display.status() == On()
```

[`tests/test_kit.py`](https://github.com/Ulef1005/wandbild/blob/main/tests/test_kit.py) shows how to test an adapter against a small server on your own computer. Don't let a test contact a real display.

## Learn from the shipped ones

- [`web_screen.py`](https://github.com/Ulef1005/wandbild/blob/main/wandbild/displays/web_screen.py) is the smallest.
- [`samsung_frame.py`](https://github.com/Ulef1005/wandbild/blob/main/wandbild/displays/samsung_frame.py) handles pairing, power, and clean-up of old pictures.

A [Hisense CanvasTV adapter](https://github.com/Ulef1005/wandbild/issues/53) is wanted. If you own a Frame other than the 2022 model, [report how it works](https://github.com/Ulef1005/wandbild/issues/42).
