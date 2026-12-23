---
audience: user
verified: 0.2
---

# Hang your first wall

At the end of this tutorial, a painting hangs on a screen in your home and changes with the time of day. You need a computer that stays on, such as a small home server or a Raspberry Pi 4, and about 10 minutes.

## Install Wandbild

With Docker, follow [Install Wandbild with Docker](../how-to/docker.md#start-it) and go on with [Open the gallery](#open-the-gallery).

Without Docker, you need Python 3.13 or later and Git.

```sh
git clone https://github.com/Ulef1005/wandbild.git
cd wandbild
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m playwright install chromium
```

The last command installs the browser that draws the walls. On Linux, add `--with-deps` to it.

## Start it

```sh
APP_HOST=0.0.0.0 .venv/bin/python -m wandbild
```

`APP_HOST=0.0.0.0` lets the other devices in your home open it. Leave it out to use Wandbild on this computer only.

## Open the gallery

1. On your phone, open `http://` followed by the computer's address and `:9100`.
2. Choose a password. Everyone at home uses the same one.
3. Leave **Start with 30 paintings** on.
4. Select **Open the gallery**. This takes about half a minute.

You can set the first password only from your home network.

## Add a display

1. Select **Add a display**.
2. Select **Web screen** and give it a name, such as Kitchen.
3. On the tablet or computer that hangs there, open the address that Wandbild shows.
4. Tap the picture once for full screen.

If you have a Samsung Frame, follow [Connect a Samsung Frame](../how-to/samsung-frame.md) instead.

The first painting appears after a few seconds. **Today** shows the same picture and says why it hangs there.

![The Today page on a phone: the TV with a snowy painting, the painting's label, and the buttons Choose and Another.](../assets/img/today-phone-light.webp#only-light)
![The Today page on a phone: the TV with a snowy painting, the painting's label, and the buttons Choose and Another.](../assets/img/today-phone-dark.webp#only-dark)

## Hang your own picture

1. Select **Art**, then **Add**.
2. Select **Choose pictures** and pick one from your phone.
3. When it appears under **New pictures**, select **Looks good**.
4. Go to **Today**, select **Choose**, and select your picture.

It hangs there until you select **Back to the plan**.

## What next

- [Add your own pictures](../how-to/your-pictures.md) shows how to add many at once and say who is on them.
- [Plan the day](../how-to/plan-the-day.md) shows how to change what hangs when.
- [Run Wandbild all the time](../how-to/run-as-a-service.md) starts it with the computer.
