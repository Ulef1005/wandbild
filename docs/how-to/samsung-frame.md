---
audience: user
verified: 0.2
---

# Connect a Samsung Frame

Wandbild sends pictures to the Art Mode of a Samsung Frame over your home network. It is tested with the 2022 model. If yours is another one, [report how it went](https://github.com/Ulef1005/wandbild/issues/42).

## Before you start

- The TV and the computer that runs Wandbild are in the same home network.
- The TV is on.
- In your router, give the TV a fixed address. Otherwise the connection can break later.

## Connect

1. In Wandbild, select **Setup**, **Displays**, and then **Add**.
2. Select **Samsung The Frame** and enter where it hangs.
3. Under **In your home network**, select your TV, then select **Add**. If it isn't in the list, [enter its address](#enter-the-address-yourself).
4. Turn the TV on so that it shows normal TV, not Art Mode.
5. Select **Start**.
6. On the TV, press **Allow** when it asks. It asks twice.
7. Put the TV into Art Mode.

The first picture appears within a few minutes.

## Enter the address yourself

The search finds only TVs that are on and in the same part of your network. From a Docker container it often finds nothing.

1. On the TV, open **Settings**, **General**, **Network**, **Network status**, and then **IP settings**. The address looks like `192.0.2.10`.
2. In Wandbild, enter it under **Address**, then select **Add**.

The search asks which TVs are there, and reads the name and model of each one that answers. It pairs with none of them and changes nothing.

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
