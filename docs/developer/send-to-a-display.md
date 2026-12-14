---
audience: developer
verified: 0.1
---

# Send a screen or a picture to a display

Use this page to put something on a display from a script, a shortcut, or another tool. Wandbild shows it in place of the plan's screen until the hold ends, then the display goes back to its plan. Each tool gets its own administrator caller, so you can revoke one tool without touching the others.

## Before you begin

- You need administrator access on the Wandbild server. A family caller and a display's own token get a `403` on these calls.
- Wandbild runs at `$WANDBILD_URL`, for example `https://wandbild.example.net`.

## Make a caller for the tool

1. On the server, run the command with the tool's name:

    ```sh
    python -m wandbild.store caller add my-shortcut --role admin
    ```

    The command prints a token once. Wandbild keeps only a hash of it, so copy the token into the tool's secret store now.
2. Export it where the tool runs:

    ```sh
    export WANDBILD_TOKEN="<the token>"
    ```
3. To revoke the tool later, run `python -m wandbild.store caller revoke my-shortcut`. The token stops working at once.

## Find the display

```sh
curl -s -H "Authorization: Bearer $WANDBILD_TOKEN" "$WANDBILD_URL/api/v1/displays"
```

Note the `id` of the display you want. The examples use `1`.

## Show a screen of the display's plan

```sh
curl -s -X POST "$WANDBILD_URL/api/v1/displays/1/show" \
  -H "Authorization: Bearer $WANDBILD_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"screen": "tomorrow", "hold": 60}'
```

- `screen` is the name of a screen in the display's own plan. To send a screen that is not in the plan, use `inline` instead, as `{"template": "art", "word": "sea"}`. Give exactly one of the two.
- `hold` is 1 to 1440 minutes, or `"tonight"`. Leave it out and the screen stays until the slot now on ends.

The answer is `202` with `{"queued": true, "hold_until": "..."}`. The display changes within a few seconds, even in quiet hours.

## Show a picture you upload

Send the file as the raw body. Set `Content-Type` to the file's type:

```sh
curl -s -X POST "$WANDBILD_URL/api/v1/displays/1/show/picture?hold=30" \
  -H "Authorization: Bearer $WANDBILD_TOKEN" \
  -H "Content-Type: image/jpeg" \
  --data-binary @photo.jpg
```

- Wandbild accepts JPEG and PNG pictures of at most 20 MB and 40 megapixels. Animated pictures and HEIC are refused: convert HEIC to JPEG first.
- Wandbild fits the picture to the display on black and never crops it. It removes the location and camera data.
- `hold` works as in the preceding section, in the query string.

## End the hold early

```sh
curl -s -X DELETE "$WANDBILD_URL/api/v1/displays/1/show" \
  -H "Authorization: Bearer $WANDBILD_TOKEN"
```

The answer is `202`, also when nothing was held.

## What the answers mean

| Status | Meaning |
|---|---|
| `202` | Queued. The display changes at its next pass, usually within seconds. |
| `401` | The token is missing or revoked. |
| `403` | The caller is not an administrator. |
| `404` | No such display, or it was removed. |
| `409` | The display has no plan, or the slot now on is an off slot, so nothing can be shown. |
| `413` | The picture is over 20 MB. |
| `415` | The `Content-Type` is not `image/jpeg` or `image/png`, or the bytes are not a JPEG or PNG. |
| `422` | A bad `hold`, an unknown screen, a bad inline screen, or a picture that cannot be read. |
| `503` | The engine is off or the store cannot be written. Try again later. |

The full request and answer shapes are in [the contract](https://github.com/Ulef1005/wandbild/blob/main/docs/contract.md) and the OpenAPI file.
