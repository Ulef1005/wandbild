---
audience: developer
verified: 0.2
---

# Write a plug-in

A plug-in is one Python file with one function. The function returns a card, and Wandbild draws it. You don't write HTML, a manifest, or a settings form.

## Start with one that works

```sh
.venv/bin/python -m wandbild new-plugin "Tide times"
```

The command writes `tide_times.py` into the `plugins` folder of the data folder. In the app, open **Setup**, **Cards**, **Add**, and it's there. Change the file, and the app uses the new version at once.

## The whole contract

```python
from wandbild.kit import Card, Item, plugin, text


@plugin("tides", "Tides", about="High and low water", every="1h",
        settings=[text("station", "Station", help="For example Cuxhaven")],
        sample={"card": Card("Cuxhaven", items=[Item("High water", "14:20")])})
def tides(settings, home):
    data = home.json("https://example.org/tides?station=" + settings["station"])
    if not data["today"]:
        return None
    items = [Item(tide["kind"], tide["time"]) for tide in data["today"]]
    return Card(settings["station"], items=items)
```

- The first two values are the plug-in's ID and its name.
- `every` is how often Wandbild asks: `5m`, `1h`, or `1d`. The least is `1m`.
- `settings` becomes the form in the app.
- `sample` is what people see before they set the plug-in up. Give a card, or settings that work without a network.
- Return `None` when there's nothing to say. The card then leaves the wall.

## What a card can hold

| Field | Meaning | Example |
| --- | --- | --- |
| `title` | A short heading | `"Vienna"` |
| `value` and `unit` | One large value | `"21"` and `"°"` |
| `text` | One sentence | `"Rain after lunch"` |
| `items` | A list of `Item(text, when, note)` | `Item("Dentist", "Fri 08:15")` |
| `icon` | The name of an icon in `wandbild/icons.py` | `"calendar"` |
| `facts` | What rules can react to | `{"weather": "snow"}` |

The shipped rules look for the facts `weather` (`snow`, `rain`, `storm`, or `fog`) and `birthday`.

## Settings

| Function | The form shows |
| --- | --- |
| `text(key, label)` | A text field |
| `secret(key, label)` | A field whose value is stored encrypted and never shown again |
| `number(key, label, low=, high=)` | A number |
| `choice(key, label, [("en", "English"), ("de", "German")])` | A menu |
| `toggle(key, label)` | A switch |
| `day(key, label)` | A date |

Each takes `help`. Text, secret, and day also take `required=False`. Your function gets values that are already checked, so it doesn't have to test for missing ones.

Use `secret` for a link that contains a key, too.

## What `home` gives you

| Call | Result |
| --- | --- |
| `home.json(url, headers)` | The parsed answer of an address |
| `home.get(url, headers)` | Its bytes |
| `home.now`, `home.today` | The time and the date |
| `home.say("Tomorrow", "Morgen")` | The text in the language of the wall |
| `home.day_name(date)` | Such as "Today" or "3 March" |

`home.json` and `home.get` have a time limit, a size limit, and two more tries, so a slow service never blocks the wall.

## When something is wrong

- Raise `NeedsSetup("The station is unknown.")` when the person can fix it. The app shows your sentence beside the form.
- Don't catch other errors. Wandbild keeps the last card for a while, logs the error, and tries again later.

## Check it

```sh
.venv/bin/python -m wandbild check
```

The command loads every add-on, draws every sample, and names the file and the line of an error.

## Write a rule for the pictures

A rule decides which pictures may hang. It is one file in the `rules` folder of the data folder, and it appears under **Day**, **Rules**, **Custom rules**.

```python
from wandbild.kit import rule, text


@rule("artist", "One artist", about="Only pictures of one artist",
      settings=[text("name", "Artist")],
      describe=lambda settings: f"Only pictures by {settings['name']}")
def artist(settings, moment, pictures):
    return [picture for picture in pictures if picture["artist"] == settings["name"]]
```

- `moment` has `day` (`weekday` or `free`), `start`, `name`, `show` (`art` or `art_info`), and `tags`.
- Each picture has `id`, `title`, `artist`, `date`, `tags`, `side` (the tags that are only in the background), `width`, `height`, and more. Don't change them.
- Return the pictures that may hang. A rule can only leave pictures out, so a private picture never comes back.
- `describe` returns the sentence that people see, without a full stop.
- A rule that fails or returns nothing is passed over.

The form can also use `tags(key, label)`, which lets people choose from the tags of their pictures. It can't use `secret`. The shipped example is `wandbild/rules/custom_rules.py`.

## Share it

To ship a plug-in with Wandbild, put the file into `wandbild/plugins/` and open a pull request. Reviewers check that:

- the sample is invented and needs no network
- every request goes through `home`
- keys and private links are `secret` settings
- no secret appears in a card, an error, or the log

[Most wanted plug-ins](https://github.com/Ulef1005/wandbild/issues/93) lists ideas. The shipped plug-ins in [`wandbild/plugins/`](https://github.com/Ulef1005/wandbild/tree/main/wandbild/plugins) are good examples, and `moon.py` is the shortest.

## With an AI coding assistant

Give the assistant this page and `wandbild/kit.py`, and ask for one file. Then run the check, and read the code before you use it. A plug-in runs with the same rights as Wandbild.
