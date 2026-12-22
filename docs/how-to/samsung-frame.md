---
audience: user
verified: 0.2
---

# Connect a Samsung Frame

Wandbild sends pictures to the Art Mode of a Samsung Frame over your home network. It is tested with the 2022 model. If yours is another one, [report how it went](https://github.com/Ulef1005/wandbild/issues/42).

## Before you start

- The TV and the computer that runs Wandbild are in the same home network.
- You know the TV's address. On the TV, open **Settings**, **General**, **Network**, **Network status**, and then **IP settings**.
- In your router, give the TV a fixed address. Otherwise the connection can break later.

## Connect

1. In Wandbild, select **Setup**, **Displays**, and then **Add**.
2. Select **Samsung The Frame**, name it, and enter the address.
3. Turn the TV on so that it shows normal TV, not Art Mode.
4. Select **Start**.
5. On the TV, press **Allow** when it asks. It asks twice.
6. Put the TV into Art Mode.

The first picture appears within a few minutes.

## What Wandbild does to the TV

It never interrupts anyone. While you watch TV, nothing is sent. When you switch the TV off, it stays off. [Leave it at that](../concepts/leave-it-at-that.md) explains this in detail.

Wandbild deletes only pictures that it sent itself.

## If it does not work

| You see | Do this |
| --- | --- |
| No answer | Check the address, and that the TV is plugged in. |
| Off | Turn the TV on. Wandbild does not wake a TV that someone switched off. |
| The TV goes dark for a few seconds, about a minute after a new picture | The TV does this by itself, and Wandbild switches it back on. If you switch it off yourself between about 50 and 120 seconds after a new picture, it also comes back on, once for each new picture. Switch it off again, and it stays off. |
| The TV goes dark later than that | On the TV, look at the Art Mode options: the motion sensor's **Sleep After** and the night mode switch it off. |
| In use | Put the TV into Art Mode. |
| The TV no longer asks | On the TV, open the device connection manager and remove Wandbild. Then select **Connect again**. |
