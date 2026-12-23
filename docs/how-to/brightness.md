---
audience: user
verified: 0.10
---

# Make the display darker in the evening

A Samsung Frame can be darker and warmer in some moments, so that it looks like a painting and not like a screen.

## Set the light for a moment

1. Select **Day**, then **Plan**, open the moment, and select **More**.
2. Under **Light**, turn on **Brightness** or **Colour tone**, and move the slider.
3. Select **Save**.

- A moment that changes nothing here leaves the display as it is. When it follows one that did, the display gets its own values back.
- When you change the brightness on the TV itself, your value stays until the next moment.
- While the TV is in use or off, nothing is sent.

These commands are not yet confirmed on a real TV. If something looks wrong on yours, [report it](https://github.com/Ulef1005/wandbild/issues/538).

## Let a light sensor decide

A frame around the TV can cover its own light sensor. With Home Assistant, any light sensor in the room can do its work:

1. In **Setup**, **Cards**, add a **Home Assistant** card with the entity of your sensor, such as `sensor.living_room_illuminance`.
2. In **Setup**, **Displays**, select the display and open **Brightness from a light sensor**.
3. Turn on **Use a sensor**, choose the card, and enter what is dark and what is bright in your room.

The sensor then decides on the brightness instead of the moments, about once a minute. The colour tone still comes from the moment. While the sensor gives no value, the last brightness stays.
