---
audience: user
verified: 0.2
---

# Add cards with information

A card shows one thing beside a picture: the weather, the next appointments, or the bin that goes out tomorrow.

![The choice of cards, each with an example: calendar, bins, birthdays, countdown, Home Assistant, moon, note, weather, and web data.](../assets/img/cards-desktop-light.webp#only-light)
![The choice of cards, each with an example: calendar, bins, birthdays, countdown, Home Assistant, moon, note, weather, and web data.](../assets/img/cards-desktop-dark.webp#only-dark)

## Add a card

1. Select **Setup**, then **Cards**, and then **Add**.
2. Choose a card and fill in its form.
3. Select **Try it** to see the card with your settings.
4. Save it.

The card then appears in the moments of your day. To choose which moment shows it, see [Plan the day](plan-the-day.md).

## The cards that ship with Wandbild

| Card | Shows | Needs |
| --- | --- | --- |
| Weather | The temperature and what is coming | A place |
| Weather warnings | Official warnings for a place in Austria | A place in Austria |
| Calendar | The next entries | An iCal link |
| Bins | Which bin goes out | The iCal link of your collection service |
| Birthdays | Who has a birthday soon | Names and dates |
| Countdown | The days until something | A date |
| Home Assistant | A sensor or any other state | An address and an access token |
| Line of the day | A line that fits the day | Lines by date or weekday |
| Moon | The phase of the moon | Nothing |
| Note | Your own text | The text |
| Web data | A value from any address that answers with JSON | An address |
| What to wear | A tip for clothes from the forecast | A place |

Weather data comes from [Open-Meteo.com](https://open-meteo.com/), and warnings come from GeoSphere Austria (CC BY 4.0).

Wandbild stores links and tokens encrypted and never shows them again.

## Add a card from someone else

A card is one Python file. Put it into the folder that **Setup**, **Cards** names at the end of the page. The card appears at once, without a restart. Add only files that you trust, because a plug-in can do anything that Wandbild can.

To write one yourself, see [Write a plug-in](../developer/plugins.md).
