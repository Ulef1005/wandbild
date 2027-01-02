---
audience: developer
verified: 0.2
---

# Add an art source

An art source searches a museum. It's one file with one function that returns a list of works. People find it under **Art**, **Add**, **From a museum**.

```python
import urllib.parse

from wandbild.kit import Work, art_source


@art_source("example", "Example Museum", about="Dutch masters, free to use", country="Netherlands")
def example(words, home):
    found = home.json("https://example.org/api/search?" + urllib.parse.urlencode({"q": words}))
    return [Work(id=item["id"], title=item["title"], artist=item["artist"], date=item["year"],
                 thumb=item["small"], image=item["large"], url=item["page"],
                 licence="CC0 1.0", credit="Example Museum")
            for item in found["works"] if item["licence"] == "CC0"]
```

Put the file into the `art` folder of the data folder, or into `wandbild/art/` for a pull request.

## More than one page

`home.page` counts from 0. When there are more works, set `home.more = True`: people then see **Show more**, and your function is asked again with the next page. A source that ignores both shows one page.

## Several museums in one source

Pass a list of `Museum(id, name, country)` as `museums`. Each one gets its own switch, and `home.museums` holds the ids of those that are on. See [`museums.py`](https://github.com/Ulef1005/wandbild/blob/main/wandbild/art/museums.py) (its id and name were renamed from `europe` to `museums`, and saved choices are migrated).

## Searching a whole archive

A source that searches a whole archive, such as [`commons.py`](https://github.com/Ulef1005/wandbild/blob/main/wandbild/art/commons.py), returns many works from one page. It uses the page id as the work id, so it stays safe in a URL path. It raises `NeedsSetup` on HTTP 429 (`web.RateLimited`).

## Rules for a source

- Return only works whose record says public domain or CC0. Use the museum's own record, or the file's record on Wikimedia Commons. Test each record, not the search.
- Return at most 24 works, with a small picture in `thumb`.
- Fill in `credit` and `licence`. Wandbild keeps them with the picture.
- Use the museum's official API, and respect its limits.

[`cleveland.py`](https://github.com/Ulef1005/wandbild/blob/main/wandbild/art/cleveland.py) and [`met.py`](https://github.com/Ulef1005/wandbild/blob/main/wandbild/art/met.py) ship with Wandbild, too.
