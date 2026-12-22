---
audience: developer
verified: 0.2
---

# Use the API

Everything the app does goes through a JSON API under `/api/v1`. Your programs can use the same one, for example to hang a picture from a script. For Home Assistant there is a [finished integration](../how-to/home-assistant.md).

## Get a key

In the app, open **Setup**, **Your home**, and create a **Key for programs**. The app shows it once. Send it with each request:

```sh
curl -H "Authorization: Bearer $WANDBILD_KEY" http://127.0.0.1:9100/api/v1/today
```

The key can do everything that you can do in the app. To change the password, a program also needs the old one. Create a new one to end the old one.

## Common calls

| Call | Does |
| --- | --- |
| `GET /api/v1/today` | Lists each display, what it shows, why, and what comes next |
| `POST /api/v1/displays/1/hold` with `{"picture": 5}` | Hangs picture 5 until you take it back |
| `POST /api/v1/displays/1/hold` with `{"picture": 5, "hours": 2}` | Hangs it for two hours |
| `POST /api/v1/displays/1/hold` with `{"rest": true, "hours": 4}` | Makes the display dark for four hours |
| `DELETE /api/v1/displays/1/hold` | Returns to the plan |
| `POST /api/v1/displays/1/another` | Hangs another picture for the rest of the moment |
| `GET /api/v1/pictures?tag=snow` | Lists pictures with a tag |
| `GET /api/v1/tags` | Lists the tags and how many pictures have each |
| `POST /api/v1/pictures` with the file as the body | Adds a picture |
| `PATCH /api/v1/pictures` with `{"ids": [5], "change": {"title": "Lake"}}` | Changes pictures |
| `GET /api/v1/health` | Says whether the displays are being checked |

A display that's in use stays untouched, whatever a program asks for.

## Full description

[`openapi.json`](../openapi.json) describes every route. The command `python -m wandbild openapi` prints it for the version you run.

Errors have a status code and one sentence for people in `error`.
