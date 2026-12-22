---
audience: user
verified: 0.2
---

# Plan the day

A day is a short list of moments. Each moment says what the wall shows until the next one starts. There are two kinds of day: a weekday and a free day.

![The plan of a weekday with four moments: Morning at 06:30, Daytime at 08:30, Evening at 17:00, and Night at 22:00.](../assets/img/plan-desktop-light.webp#only-light)
![The plan of a weekday with four moments: Morning at 06:30, Daytime at 08:30, Evening at 17:00, and Night at 22:00.](../assets/img/plan-desktop-dark.webp#only-dark)

## Change a moment

1. Select **Day**, then **Plan**.
2. Choose **Weekday** or **Free day**.
3. Select a moment and change its name, its start, or what it shows.

| Show | What hangs |
| --- | --- |
| Art | One picture |
| Art and information | A picture with up to three cards beside it |
| Collage | Several pictures with the same tag |
| Information | Up to six cards |
| Rest | The display goes dark |
| Leave alone | Wandbild does nothing to the display |

Under **Which pictures**, choose tags such as Evening or Mia. Without a tag, any picture that fits the time of year can hang.

## Hang several pictures at once

Upright pictures leave much of a wide screen empty. A collage fills it with several of them.

1. Open the moment and choose **Collage**.
2. Under **Layout**, keep **Wandbild chooses** or select a layout.

| Layout | What it shows |
| --- | --- |
| Three side by side | Three upright pictures, nothing cut off |
| One large | A large picture, five small ones, and the date |
| Mixed grid | Seven pictures of different shapes and the date |

All pictures of a collage share one tag:

1. During an occasion such as Christmas, it is the tag of the occasion.
2. Otherwise it is one of the tags you chose for the moment, another one each time. With Skiing and Sea, one collage shows skiing and a later one the sea, never both.
3. Without a tag, Wandbild takes a subject such as Cats from the first picture.

Pictures in the same style, such as Photo or Painting, come together when there are enough of them. A tag that is only in the background doesn't count, and your custom rules apply to each picture. When too few pictures share the tag, one picture hangs.

## Change the picture more often

One picture hangs for the whole moment. To see more of them, open the moment, select **More**, and enter a number such as 30 under **Minutes until the next picture**. The smallest is 5. Leave the field empty to go back to one picture.

- Pictures you have not seen for the longest time come first.
- A display that you switched off stays off, and a picture that you chose with the remote stays until the next moment.
- A picture for a special day, such as a birthday, stays all day when it is the only one.
- A Samsung Frame can go dark for a few seconds about a minute after each new picture. Wandbild switches it on again.

## Make the picture darker in the evening

A Samsung Frame can be darker and warmer in some moments, so that it looks like a painting and not like a screen.

1. Open the moment and select **More**.
2. Under **Light**, turn on **Brightness** or **Colour tone**, and move the slider.

- A moment that changes nothing here leaves the display as it is. When it follows one that did, the display gets its own values back.
- When you change the brightness on the TV itself, your value stays until the next moment.
- While the TV is in use or off, nothing is sent.

These commands are not yet confirmed on a real TV. If something looks wrong on yours, [report it](https://github.com/Ulef1005/wandbild/issues/538).

### Let a light sensor decide

A frame around the TV can cover its own light sensor. With Home Assistant, any light sensor in the room can do its work:

1. In **Setup**, **Cards**, add a **Home Assistant** card with the entity of your sensor, such as `sensor.living_room_illuminance`.
2. In **Setup**, **Displays**, select the display and open **Brightness from a light sensor**.
3. Turn on **Use a sensor**, choose the card, and enter what is dark and what is bright in your room.

The sensor then decides on the brightness instead of the moments, about once a minute. The colour tone still comes from the moment. While the sensor gives no value, the last brightness stays.

## Add or remove a moment

- Select **Add a moment** at the end of the list.
- To remove one, open it and select **Remove this moment**. Select **Undo** if it was a mistake.

## Make a date a free day

Weekends are free days. For public holidays, open **Setup**, then **Your home**, and enter a calendar link under **Holidays**.

For a single date, select **This week** and turn on **Free day** beside it. The same page shows what hangs on each of the next days, and it follows your changes by itself.

![The next days with the pictures planned for each moment, and a Free day switch beside each date.](../assets/img/week-desktop-light.webp#only-light)
![The next days with the pictures planned for each moment, and a Free day switch beside each date.](../assets/img/week-desktop-dark.webp#only-dark)

## Start again

Select **Reset both days** to return to the days that Wandbild ships with. Your pictures, cards, and rules stay.
