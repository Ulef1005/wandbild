---
audience: developer
verified: 0.5
---

# Add a place with albums

An album source connects a photo service. It's one file with one class of three methods. People find it under **Setup**, **Photo albums**.

```python
from wandbild.kit import Album, Albums, Photo, album_source, secret, text


@album_source("example", "Example Photos", about="Albums of your photo server",
              settings=[text("address", "Address"), secret("key", "Key")])
class Example(Albums):
    def albums(self):
        return [Album(item["id"], item["name"], item["count"]) for item in self._ask("/albums")]

    def photos(self, album):
        for item in self._ask(f"/albums/{album.id}/photos"):
            if item["kind"] == "image":
                yield Photo(item["id"], name=item["file"], taken=item["day"])

    def picture(self, photo):
        return self.home.get(f"{self.settings['address']}/photos/{photo.id}.jpg",
                             {"Authorization": self.settings["key"]}, limit=60_000_000, timeout=60)

    def _ask(self, path):
        return self.home.json(self.settings["address"] + path, {"Authorization": self.settings["key"]})
```

Put the file into the `albums_from` folder of the data folder, or into `wandbild/albums_from/` for a pull request.

Wandbild does the rest. It shows the albums, copies new photos, adds the tags, and removes a photo that left its album.

## Rules for a source

- Only read. Never change anything in the service.
- `photos` returns the newest first. Leave out videos, and everything in a trash, an archive, or a locked folder.
- An ID stays the same for as long as the photo exists.
- If a list can't be read completely, raise an error. A list that is too short takes photos off the wall.
- `picture` returns JPEG, PNG, or WebP. `NotThere` is raised when the service answers without the photo, and Wandbild tries it again later.
- Raise `NeedsSetup("The key has expired.")` when the person can fix it.

A search that needs a POST request works with `self.home.json(address, headers, send={"album": album.id})`.

[`immich.py`](https://github.com/Ulef1005/wandbild/blob/main/wandbild/albums_from/immich.py) ships with Wandbild.
