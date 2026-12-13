---
audience: user
verified: 0.1
---

# Show Wandbild on any screen with a browser

A web screen is a display that needs no app and no pairing. A page in the screen's browser shows the display's current picture full screen. It fetches a new picture when the slot changes. Use it for a streaming box, a tablet or an old monitor. For an e-paper display, use the plain image address.

## Make the display and its address

1. Create a display of the type **Web screen**, with the size your screen takes. Wandbild answers with the display's token, **once**. Copy it now.
2. The page of display 3 is at `https://wandbild.example/api/v1/displays/3/screen#token=THE-TOKEN`. Use your own address and the display's number.
3. The part after `#` is the token. A browser does not send it to a server, so it stays out of logs. Some devices cannot set it; for them, use `?token=THE-TOKEN` before the `#`.

If you lose the token, make a new one in **Displays**: the old one stops working at once.

## Keep the token safe

- **Use HTTPS.** Over plain HTTP, a token in the address can be read by anyone on the network.
- The token can stay in the browser history of the screen device. That is the price of an address that opens without a login.
- If a device is lost, **revoke or make a new token** in Displays. The token reaches only that display's picture, nothing else.
- A token is not a password for the app: it cannot change anything.

## On a streaming box

1. Open the browser on the box and go to the page address from step 2.
2. Bookmark it, then choose the bookmark as the home page if the browser has that setting.
3. Switch the box's screensaver off, or the page stops when the box sleeps.

## On a tablet in kiosk mode

1. Open the page address in the tablet's browser, then add it to the home screen, or set it as the start page of your kiosk app.
2. Keep the tablet on power and set its screen to stay awake.
3. Turn the tablet to the shape of the picture. The picture is shown whole, on black, so a different shape leaves black bars.

## On an e-paper device

An e-paper device cannot run the page. Give it the picture address instead: `https://wandbild.example/api/v1/displays/3/picture?token=THE-TOKEN`. Each fetch returns the picture the display shows now. Set the device to fetch as often as it can, and choose a size from the display's list that matches its panel.

An e-paper device fetches less often than every 30 seconds, so Wandbild may show its state as **unknown** between fetches. Wandbild counts a screen as gone when it has not fetched for 60 seconds.

## What you see in Wandbild

- The display shows **unknown** when its screen has not fetched a picture for 60 seconds. A closed tab looks the same as a broken one.
- After a slot changes, the state can read **mismatch** for up to 30 seconds, until the screen fetches the new picture. That is expected.
- In a slot with the display off, the screen goes black. In an Art Mode slot, the last picture stays.
