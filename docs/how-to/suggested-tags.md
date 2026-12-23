---
audience: user
verified: 0.10
---

# Get tags suggested

A service can look at your pictures and suggest tags such as Winter, Sea, or Christmas. You decide which ones are added. This is off until you connect a service, and Wandbild works fully without it.

## Choose a service

| Service | Where it looks | Cost |
| --- | --- | --- |
| Ollama | On your own computer | Free. A computer without a video card can need minutes for each picture |
| Claude | Online, at Anthropic | Paid. With the Haiku model, at most about $1.30 for 1,000 pictures |

Neither has been tried with the real service yet, only with a simulated one. If you use one, [report how it went](https://github.com/Ulef1005/wandbild/issues).

## Connect it

1. For Ollama, [install it](https://ollama.com/download) on a computer in your home, and run `ollama pull qwen3-vl:8b`. For Claude, create an API key in the [Claude Console](https://platform.claude.com/).
2. Under **Setup**, open **Suggested tags** and select the service.
3. Enter the address or the key, and select **Connect**.

Nothing is sent yet.

## Let it look

- Turn on **Look at new pictures** to get suggestions for everything you add from now on.
- Select **Stop looking** to end it. That also turns off **Look at new pictures**.
- Select **Look at older pictures** for those that were never looked at. Wandbild shows the highest price first.
- Under **Art**, select some pictures, then **Describe**, then **Suggest tags**.

## Accept or leave out

Under **Art**, select the button that says how many pictures have suggestions. Tap a tag to leave it out, then select **Add**. **None** leaves out all of them.

A suggestion never changes or removes a tag that you set. A tag that you left out isn't suggested again for that picture.

## What leaves your home

For each picture, the service gets a copy with at most 640 pixels on its long side, and the list of Wandbild's own tags. It doesn't get the title, the filename, names of people, your own tags, the date, or the place.

- **With Ollama**, the copy goes to the address you entered. Wandbild refuses models that Ollama runs on its own servers. Only addresses that home networks use count as your home. Every other one, also one from Tailscale, is treated like an online service. Wandbild can't tell when such an address leads to another place through a VPN, so don't enter one that does.
- **With an online service**, private pictures stay at home. They leave it only when you turn on **Send private pictures, too**. When you connect another service, or change the connection or its key, this is off again.

The picture itself can still show a face, a name on a birthday cake, or an address on a letter. Mark such a picture as private.

## Keep to a limit

Under **Most to spend in a month**, enter an amount in dollars. The start value is 5. Wandbild stops before a picture that could go over it, and goes on next month or when you raise the amount. The sum is Wandbild's own count from the published prices, so set a limit in the account of the service, too.

When the key stops working, Wandbild stops and says so on this page.
