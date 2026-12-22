---
audience: developer
verified: 0.10
---

# Add a service that suggests tags

A tagging service looks at one picture and names tags. It's one file with one class. People find it under **Setup**, **Suggested tags**.

```python
import base64

from wandbild.kit import Seen, Tagger, prompt, schema, secret, tagger


@tagger("example", "Example", about="An online service. You pay for each picture.", settings=[secret("key", "Key")])
class Example(Tagger):
    def address(self):
        return "https://api.example.com"

    def each(self):
        return 0.002

    def check(self):
        self.home.json(self.address() + "/account", self._headers())

    def look(self, jpeg, tags):
        answer = self.home.post(self.address() + "/look", {
            "image": base64.b64encode(jpeg).decode(), "question": prompt(tags), "form": schema(tags)}, self._headers())
        return Seen(answer["main"], answer["background"], cost=answer["dollars"])

    def _headers(self):
        return {"Authorization": self.settings["key"]}
```

Put the file into the `taggers` folder of the data folder, or into `wandbild/taggers/` for a pull request.

## The methods

| Method | What it does |
| --- | --- |
| `look` | Gets a small JPEG and the tag names by topic. Returns `Seen` with the main tags, the tags of the background, and the cost in dollars |
| `check` | Raises `NeedsSetup` when the settings don't work. It must be free and send no picture |
| `address` | Says where the pictures go. Without it, Wandbild assumes that they leave the house |
| `each` | The most that one picture can cost, in dollars. Wandbild keeps this amount free below the limit |

`prompt` and `schema` give a language model the question and the form of the answer. A service with its own words can ignore both and translate its words into the given names.

## What Wandbild does for every service

- It never gives the service a title, a filename, or a tag that a person made.
- It keeps private pictures at home, unless a person allowed them to leave.
- It ignores tags that were not offered, and tags that were decided before.
- It asks a person before a tag is added.
- It tries a picture at most three times, and stops when the key is refused.

## Rules for a service

- Report the cost also when there's no result, such as when the service declined the picture. Return `Seen(cost=...)` then.
- Raise `NeedsSetup("The account has no credit left.")` when the person can fix it.
- Never write the key or the picture to a log.

[`claude.py`](https://github.com/Ulef1005/wandbild/blob/main/wandbild/taggers/claude.py) and [`ollama.py`](https://github.com/Ulef1005/wandbild/blob/main/wandbild/taggers/ollama.py) ship with Wandbild.
